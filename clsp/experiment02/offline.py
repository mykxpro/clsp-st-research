"""Separate solver-only evidence. Never modify a generation or its first classification."""

import time

from .design import RUNS, atomic, check, digest, instance, read, sha
from .engine import integrity, stages_for
from .environment import Monitor, code, machine, utc
from .frame import AUDIT, load
from .journal import lock
from .parse import assess
from .solver import combine, solve, verify


def jobs(db):
    check(db.m["mode"] == "formal", "formal only")
    integrity(db)
    out = {}
    for s in db.slots:
        slot = s["slot"]
        e = db.events.get(slot, {})
        check(
            "complete" in e and (not e["complete"]["incident"] or "resolved" in e),
            "incomplete formal collection",
        )
        if e["scored"]["result"]["status"] == "feasible_unproven":
            out[slot] = dict(
                slot=slot,
                input=e["parsed"]["result"]["input"],
                g=s["g"],
                validation=digest(stages_for(e)),
                manifest=db.seal,
                policy=db.m["decision"]["offline"],
            )
    return out


def immutable(p, data):
    if p.exists():
        check(read(p) == data, "changed job evidence")
    else:
        atomic(p, data)


def plan(db):
    queue = jobs(db)
    folder = db.root / "references"
    for slot, j in queue.items():
        immutable(folder / slot / "job.json", j)
    budget = dict(
        eligible=len(queue),
        hours=len(queue) * db.m["decision"]["offline"]["cap"] / 3600,
        queue_sha=digest(queue),
        collection=db.last,
    )
    immutable(folder / "budget.json", budget)
    return dict(**budget, approval=digest(budget))


def evidence(root, job, prior, execute=False, review=False, solver=solve):
    p = root / "result.json"
    _, a, _ = assess(job["g"], job["input"])
    check(a and instance(a) == job["input"], "offline data")
    policy = job["policy"]
    if not p.exists():
        if not execute:
            return None
        attempts = list(root.glob("begin-*.json"))
        check(not attempts or review, "interrupted offline job needs explicit restart")
        atomic(
            root / f"begin-{len(attempts)}.json", dict(at=utc(), restart=bool(attempts))
        )
        start = time.monotonic()
        with Monitor() as mon:
            r = solver(
                a, "offline", policy, prior[-1]["plan"] if policy["start"] else None
            )
        immutable(
            p,
            dict(
                job=digest(job),
                solve=r,
                resources=mon.summary(),
                elapsed=time.monotonic() - start,
            ),
        )
    result = read(p)
    r = result["solve"]
    check(
        result["job"] == digest(job)
        and r["input_sha"] == sha(job["input"])
        and "WorkLimit" not in r["settings"]
        and r["settings"]["TimeLimit"] == policy["cap"]
        and r["start"] == policy["start"],
        "offline mismatch",
    )
    best = combine(a, prior + [r])
    return dict(
        result, combined=best, improvement=prior[-1]["objective"] - best["objective"]
    )


def references(db, approval, resume=False, review=False):
    folder = db.root / "references"
    check(
        approval == digest(read(folder / "budget.json")) == plan(db)["approval"],
        "approve the planned budget digest first",
    )
    check(resume == (folder / "started.json").exists(), "wrong reference start/resume")
    if not resume:
        atomic(folder / "started.json", dict(at=utc(), approval=approval))
    for slot, j in jobs(db).items():
        if getattr(db, "pause", lambda: False)():
            break
        evidence(folder / slot, j, stages_for(db.events[slot]), True, review)
    return plan(db)


def calibration(resume=False, review=False):
    frame, info = load()
    root = RUNS / "pilot/calibration"
    with lock(root):
        check(
            (root / "settings.json").exists() == resume,
            "wrong calibration start/resume",
        )
        immutable(
            root / "settings.json", dict(machine=machine(), code=code(), audit=info)
        )
        out = {}
        for x in ["X12429a", "X22429a", "X32429a"]:
            a = frame[x[:-1]][0]
            p = AUDIT / "extended" / (x + ".json")
            old = read(p if p.exists() else AUDIT / "plans" / (x + ".json"))
            check(
                old["ttm"] == x
                and old["status"] == "feasible_unproven"
                and not old.get("optimal"),
                "ineligible calibration",
            )
            proof = verify(a, old["plan"], old["incumbent"], old["bound"])
            # Retain original evidence separately. The prior is a checked incumbent, not a new timed run.
            job = dict(
                input=instance(a),
                g=x[:-1],
                policy=dict(cap=300, start=True),
                source=digest(old),
                initial={
                    k: old.get(k)
                    for k in ("incumbent", "bound", "work", "gap", "status")
                },
            )
            immutable(root / x / "job.json", job)
            prior = dict(
                objective=old["incumbent"],
                bound=old["bound"],
                plan=old["plan"],
                input_sha=sha(instance(a)),
                check=proof,
                stage="audit",
                status=old["status"],
                code=old["solver_status"],
                solutions=True,
            )
            out[x] = evidence(root / x, job, [prior], True, review)["combined"]
        return out
