"""Experiment 02. Defaults are offline. Run from the project root."""

import argparse
import os
import sys
from pathlib import Path

from .design import CLIENT, ENDPOINT, REPORTS, RUNS, check, digest, js, read
from .engine import integrity, run
from .environment import (
    code,
    inspect,
    preflight,
    sample,
    snapshot,
    tokenizer,
    verified_server,
)
from .frame import load
from .inference import Local
from .journal import create, lock, opened, path
from .offline import calibration, plan, references
from .rehearsal import dry
from .report import report


def parser():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="action", required=True)
    for k in ["inspect", "verify-data", "preflight"]:
        sub.add_parser(k)

    def named(q):
        q.add_argument("name", help="immutable run ID")

    def expected(q):
        q.add_argument(
            "--manifest", required=True, help="SHA-256 returned at plan or freeze"
        )

    def review(q):
        q.add_argument(
            "--reviewed-incident",
            action="store_true",
            help="consume ambiguous dispatch without retry, acknowledge a pause or repeat interrupted solve",
        )

    named(sub.add_parser("dry-run"))
    for mode, ops in [
        ("pilot", ["plan", "run", "resume", "report", "calibrate-solver"]),
        ("formal", ["freeze", "run", "resume"]),
        ("references", ["plan", "run", "resume"]),
    ]:
        inner = sub.add_parser(mode).add_subparsers(dest="operation", required=True)
        for op in ops:
            q = inner.add_parser(op)
            if op == "calibrate-solver":
                q.add_argument(
                    "--execute-calibration", action="store_true", required=True
                )
                q.add_argument("--resume", action="store_true")
                review(q)
                continue
            named(q)
            if op == "freeze":
                q.add_argument("--authorize-draw", action="store_true", required=True)
                q.add_argument(
                    "--decision",
                    type=Path,
                    required=True,
                    help="reviewed JSON with pilot, evidence, budget and policy",
                )
            if op == "plan" and mode == "pilot":
                q.add_argument(
                    "--authorize-pilot-plan", action="store_true", required=True
                )
            if op in ("run", "resume") or mode == "references":
                expected(q)
                if op == "plan":
                    continue
                q.add_argument("--execute-" + mode, required=True, action="store_true")
                if mode == "references":
                    q.add_argument("--budget", required=True)
                else:
                    q.add_argument("--endpoint", required=True, choices=[ENDPOINT])
                if op == "resume":
                    review(q)
    for k in ("validate", "score", "verify-run", "analyse", "export"):
        q = sub.add_parser(k)
        q.add_argument("mode", choices=["mock", "pilot", "formal"])
        named(q)
        if k == "validate":
            q.add_argument(
                "--finish-saved",
                action="store_true",
                help="explicitly finish saved responses including missing solves",
            )
            review(q)
        if k in ("analyse", "export"):
            q.add_argument(
                "--confirmatory",
                action="store_true",
                help="require full formal or synthetic design",
            )

    def strict(q):
        q.allow_abbrev = False
        for item in q._actions:
            if isinstance(item, argparse._SubParsersAction):
                for child in item.choices.values():
                    strict(child)

    strict(p)
    return p


def current():
    pid = verified_server()
    pre = read(REPORTS / "deployment.json")
    check(
        pre["context_verified"]
        and pre["code"] == code()
        and pre["snapshot"] == snapshot()
        and pre["largest"]["status"] in ("optimal", "feasible_unproven", "unresolved"),
        "rerun offline preflight with pinned deployment",
    )
    check(
        sample()["free"] >= 5 * 2**30 and sample()["available"] >= 2**30,
        "resource margin",
    )
    return pre, pid


def review_pilot(decision):
    pilot = decision["pilot"]
    with opened("pilot", pilot, decision["manifest"]) as db:
        integrity(db)
        check(
            len(db.order) == 54 and all("complete" in db.events[s] for s in db.order),
            "incomplete pilot",
        )
        out = path("pilot", pilot, True) / db.last[:16]
        diag = read(out / "pilot.json")
        check(
            decision["head"] == db.last
            and decision["pilot_sha"] == digest(diag)
            and diag["verdict"] != "BLOCKED",
            "pilot evidence",
        )
        check(
            decision["pilot_reviewed"] is True
            and decision["no_open_faults"] is True
            and len(decision["rationale"].strip()) >= 20,
            "document pilot review",
        )
        offline = decision["offline"]
        check(
            type(offline["cap"]) is int
            and offline["cap"] > 0
            and type(offline["start"]) is bool
            and offline["work_limit"] is None,
            "offline policy",
        )
        slow = diag["projected"]["0"]["elapsed"]
        check(
            slow
            and decision["serial_hours"] >= slow["slow"] / 3600
            and decision["offline_hours"] >= 2268 * offline["cap"] / 3600
            and sample()["free"]
            >= decision["disk_bytes"]
            >= diag["storage"]["with_backup"]
            + 2 * diag["storage"]["offline_worst_proxy"]
            and decision["timeout_s"] == CLIENT["timeout_s"],
            "compute plan insufficient",
        )


def execute(a):
    op = getattr(a, "operation", None)
    action = a.action
    if action == "inspect":
        return inspect()
    if action == "verify-data":
        return load()[1]
    if action == "preflight":
        return preflight()
    if action == "dry-run":
        return dry(a.name)
    if op == "calibrate-solver":
        return calibration(a.resume, a.reviewed_incident)
    if op == "freeze" or (action == "pilot" and op == "plan"):
        with lock(RUNS):
            pre, pid = current()
            decision = None
            if op == "freeze":
                decision = read(a.decision)
                review_pilot(decision)
            return dict(manifest=create(action, a.name, pre, decision))
    mode = ("formal" if action == "references" else action) if op else a.mode
    expected = getattr(a, "manifest", None)
    if expected is not None:
        check(len(expected) == 64, "manifest digest required")
    with opened(mode, a.name, expected) as db:
        if action == "references":
            if op == "plan":
                return plan(db)
            return references(
                db, a.budget, op == "resume", getattr(a, "reviewed_incident", False)
            )
        if op in ("run", "resume"):
            with lock(RUNS / "issuer"):
                pre, pid = current()
                check(
                    pre["snapshot"] == db.m["preflight"]["snapshot"], "deployment drift"
                )
                check(bool(db.order) == (op == "resume"), "wrong start/resume")
                if mode == "formal":
                    check(
                        sample()["free"] >= db.m["decision"]["disk_bytes"],
                        "disk budget",
                    )
                run(
                    db,
                    Local(pid),
                    tokenizer(),
                    pid,
                    getattr(a, "reviewed_incident", False),
                )
                return dict(terminal=len(db.order), head=db.last)
        if action == "validate" and a.finish_saved:
            run(
                db,
                tok=tokenizer() if mode != "mock" else None,
                review=a.reviewed_incident,
            )
        if action in ("validate", "verify-run", "score"):
            integrity(db)
            return dict(
                verified=db.n, issued=len(db.order), manifest=db.seal, head=db.last
            )
        return report(db, getattr(a, "confirmatory", False), action == "export")


def main():
    os.umask(0o077)
    args = parser().parse_args()
    try:
        print(js(execute(args)))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(
            "Stopped.",
            str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
