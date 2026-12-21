"""Experiment adapters translate frozen Studio designs into native engine calls.

Only explicit launches write journals. Public projections omit candidates, plans,
reference labels, prompt bodies, raw responses and all private random streams.
"""

import secrets
import time
from collections import Counter
from pathlib import Path

from clsp.experiment02 import design as d
from clsp.experiment02.design import atomic, check, digest, read
from clsp.pilot03 import design as one

from .models import GPT, QWEN, BeforeDispatch, sampling


def controls(body):
    args = body.get("chat_template_kwargs", {})
    effort = body.get("reasoning_effort") or args.get("reasoning_effort")
    if "enable_thinking" in args:
        effort = "on" if args["enable_thinking"] else "off"
    return dict(
        tokens=body["max_tokens"], temperature=body["temperature"], reasoning=effort or "default"
    )


def protocol(c):
    return {
        stage: sampling(c["model"], c[stage]) for stage in ("generation", "repair") if stage in c
    }


def public_solve(r):
    return {
        k: r.get(k)
        for k in (
            "status",
            "work",
            "runtime",
            "runtime_s",
            "objective",
            "incumbent",
            "bound",
            "gap",
            "distortion",
        )
        if k in r
    }


def first_results(s, folder):
    from clsp.pilot03.study import status

    calls = list(s["generations"].values())
    initial = Counter()
    arms = Counter()
    audit = []
    within = Counter()
    for key, c in s["cases"].items():
        if not c["initial"]:
            continue
        r = c["solves"][c["initial"]]
        initial[r["status"]] += 1
        ref = folder / "references" / f"{key}.json"
        row = dict(
            case=key,
            original=public_solve(r),
            utilisation=c["metrics"]["utilisation_pct"],
            branches={},
        )
        if ref.is_file():
            row["reference"] = public_solve(read(ref))
        for arm, b in c["branches"].items():
            st = status(b)
            calls.extend(b["calls"])
            arms[arm + " " + st] += 1
            solution = c["solves"][b["current"]]
            change = max(
                abs(x / y - 1) for x, y in zip(solution["capacity"], c["original"]["capacity"])
            )
            utilisation = one.metrics(one.candidate(c["original"], solution["capacity"]))[
                "utilisation_pct"
            ]
            on_target = st == "feasible" and 89 <= utilisation <= 91
            within[arm] += int(on_target)
            row["branches"][arm] = dict(
                outcome=st,
                feasible_in_target=on_target,
                attempts=len(b["calls"]),
                change_pct=100 * change,
                utilisation=utilisation,
                solver=public_solve(solution),
            )
        audit.append(row)
    return dict(
        feasible_in_target=dict(within),
        generation_outcomes=dict(Counter(r["outcome"] for r in s["generations"].values())),
        max_sampled_server_rss=max(
            (r.get("peak_server_rss") or r.get("server_rss") or 0 for r in calls), default=0
        ) or None,
        generated=len(s["generations"]),
        requests=len(calls),
        originals=dict(initial),
        repair_branches=dict(arms),
        repair_cohort=initial["infeasible"],
        tokens=sum(x.get("completion_tokens") or 0 for x in calls),
        seconds=sum(x.get("seconds") or 0 for x in calls),
        cases=audit,
    )


class Repair:
    id = "01"
    name = "Generation and repair"
    storage = Path("research_runs/studio")
    requires_review = False

    def default(self):
        return dict(
            experiment=self.id,
            mode="formal",
            seed=20261217,
            size=[3, 5],
            replications=50,
            model=GPT,
            generation=dict(tokens=8192, reasoning="low", temperature=0.6),
            repair=dict(tokens=24576, reasoning="low", temperature=0.3),
        )

    def validate(self, c):
        if c["mode"] == "formal":
            check(
                type(c["replications"]) is int and 1 <= c["replications"] <= 500,
                "Invalid replications",
            )
            check(isinstance(c["size"], list) and len(c["size"]) == 2, "Invalid dimensions")
        else:
            check(
                c["size"] is None and type(c["replications"]) is int and c["replications"] == 3,
                "Fixed pilot schedule",
            )

    def describe(self, c):
        # The native pilot schedule fixes three rounds and rejects an explicit override.
        rows = one.schedule(
            c["mode"],
            c["seed"],
            tuple(c["size"]) if c["mode"] == "formal" else None,
            c["replications"] if c["mode"] == "formal" else None,
        )
        prompts = {}
        for row in rows:
            k, n, t = row["label"], row["products"], row["periods"]
            prompts[f"{k} · {n} × {t}"] = [
                dict(role="system", content=one.GENERATION_SYSTEM_PROMPT),
                dict(role="user", content=one.generation_text(k, n, t)),
            ]
        return dict(
            conditions="G-A · Conversational, G-B · Structured, G-C · Mathematical",
            version=one.VERSION,
            planned=len(rows),
            repair_limit=len(rows) * 9 if c["mode"] == "formal" else 0,
            dimensions=f"{n} × {t}" if c["mode"] == "formal" else "3 × 5 and 6 × 15",
            prompts=prompts,
        )

    def execute(self, run, client, action, review):
        from clsp.experiment02.environment import Monitor
        from clsp.pilot03.analysis import export
        from clsp.pilot03.study import Study, status

        c = run.config

        def verify_before_reservation():
            # Study checkpoints the reservation before invoking its sender.
            # A known outage must not spend a generation or repair attempt.
            try:
                client.verify()
            except ValueError as exc:
                raise BeforeDispatch(f"{exc} No request reserved. Refresh and resume.") from exc

        def failure_note(record):
            failure = record.get("failure") or record.get("outcome", "unknown")
            code = record.get("http")
            return f"MLX failure ({failure}" + (f", HTTP {code}" if code else "") + "). "

        def send(record):
            body = dict(
                record["settings"],
                messages=[
                    dict(role="system", content=record["system"]),
                    dict(role="user", content=record["prompt"]),
                ],
            )
            with Monitor(client.pid) as monitor:
                start = time.monotonic()
                reply = client(body)
                elapsed = time.monotonic() - start
            # Keep the original end-of-request sample separate for historical comparisons.
            record["server_rss"] = monitor.data[-1]["server"]
            record["peak_server_rss"] = monitor.summary()["peak"]["server"]
            text = reply.get("text")
            response_model = reply.get("model")
            mismatch = bool(reply.get("model_mismatch")) or (
                response_model is not None and response_model != c["model"]
            )
            if reply.get("failure"):
                record["failure"] = reply["failure"]
                if "http" in reply:
                    record["http"] = reply["http"]
            record.update(
                seconds=elapsed,
                response_model=response_model,
                model_mismatch=mismatch,
                finish_reason=reply.get("finish"),
                prompt_tokens=reply.get("prompt"),
                completion_tokens=reply.get("completion"),
                total_tokens=reply.get("total"),
                response_sha256=one.digest(text) if text else None,
                outcome="transport_error"
                if reply.get("failure") or mismatch or response_model is None
                else "truncated"
                if reply["finish"] == "length"
                else "returned"
                if reply["finish"] == "stop"
                else "transport_error",
            )
            return text

        p = run.meta["deployment"]
        study = Study(
            run.id,
            c["mode"],
            c["seed"],
            tuple(c["size"]) if c["mode"] == "formal" else None,
            c["replications"] if c["mode"] == "formal" else None,
            root=run.folder.parent,
            profile=dict(
                **protocol(c),
                declared_checkpoint_revision=p["revision"],
                declared_context_tokens=p["context"],
                studio=run.seal,
            ),
            sender=send,
        )
        path = run.folder / "manifest.json"
        if path.exists():
            check(read(path) == study.spec, "Changed study manifest")
        else:
            atomic(path, study.spec)
        run.update(archive=digest(study.spec))
        uncertain = ("delivery_unknown", "transport_error", "interrupted")
        for key, row in study.slots.items():
            while True:
                if run.paused():
                    return
                s = study.read()
                g = s["generations"].get(key)
                case = s["cases"].get(key)
                if action == "reference":
                    if (
                        case
                        and case["initial"]
                        and case["solves"][case["initial"]]["status"] == "infeasible"
                    ):
                        ref = study.folder / "references" / f"{key}.json"
                        if not ref.exists() or read(ref)["status"] not in ("optimal", "impossible"):
                            study.reference(key)
                    break
                if not g:
                    run.progress("generate", key, len(s["generations"]))
                    verify_before_reservation()
                    study.generate(key)
                    continue
                if g["outcome"] in uncertain and "acknowledged" not in g:
                    check(
                        review,
                        failure_note(g) + "Review uncertain generation. Count it once without replay.",
                    )
                    study.recover(key, None, review)
                    review = None
                    continue
                if not case:
                    break
                if not case["initial"]:
                    run.progress("solve", key, len(s["generations"]))
                    result = study.solve(key)
                    run.progress_callback(solver=result["status"])
                    continue
                if case["solves"][case["initial"]]["status"] == "unresolved":
                    check(review, "Solver unresolved. Review before solving again.")
                    study.solve(key, review)
                    review = None
                    continue
                arm = next(
                    (
                        k
                        for k in row["order"]
                        if k in case["branches"]
                        and status(case["branches"][k])
                        not in ("feasible", "exhausted", "unresolved")
                    ),
                    None,
                )
                if not arm:
                    break
                b = case["branches"][arm]
                if status(b) != "ready" or b.get("blocked"):
                    detail = failure_note(b["calls"][-1]) if status(b) in uncertain else ""
                    check(
                        review,
                        detail + "Review the interrupted branch before recovery. No request will be replayed.",
                    )
                    study.recover(key, arm, review)
                    review = None
                    continue
                run.progress("repair", key + " · " + arm, len(s["generations"]))
                verify_before_reservation()
                result = study.repair(key, arm, len(b["calls"]) + 1)
                run.progress_callback(solver=result["outcome"])
        export(study)
        run.finish(first_results(study.read(), study.folder))


class Originality:
    id = "02"
    name = "Generation and originality"
    storage = Path("runs/experiment-02/studio")
    requires_review = True

    def default(self):

        return dict(
            experiment=self.id,
            mode="pilot",
            seed=20261217,
            replications=2,
            model=QWEN,
            generation=dict(tokens=16384, reasoning="on", temperature=0.6),
        )

    def validate(self, c):
        formal = c["mode"] == "formal"
        if formal:
            check(c["seed"] is None, "Formal seed is private")
        check(
            type(c["replications"]) is int and c["replications"] == (7 if formal else 2),
            "Invalid v3 rounds",
        )

    def describe(self, c):
        from clsp.experiment02.fixtures import fixtures

        f, _ = fixtures({})
        g = next(iter(f))
        return dict(
            conditions="A · Direct, B · Example, C · Example plus originality",
            version="v3",
            planned=54 if c["mode"] == "pilot" else 2268,
            repair_limit=0,
            dimensions="10, 20 or 30 × 20",
            prompts={a: d.messages(g, a, f[g][0]) for a in "ABC"},
        )

    def history(self):
        from clsp.experiment02.frame import load

        return load()

    def execute(self, run, client, action, review):
        from clsp.experiment02 import engine, journal, offline, report
        from clsp.experiment02.environment import SERVING
        from clsp.experiment02.fixtures import fixtures
        from clsp.experiment02.originality import index

        c = run.config
        folder = run.folder
        mode = c["mode"]
        history, info = self.history()
        frame, proof = fixtures(history) if mode == "pilot" else (history, {})
        initial = action in ("start", "freeze")
        path = folder / "archive.json"
        sample = protocol(c)["generation"]
        if initial:
            check(
                not path.exists() and not (folder / "seed.json").exists(),
                "Allocation already claimed",
            )
            # Check every possible rendering before drawing any formal label.
            for g, items in frame.items():
                for a in items:
                    for arm in "ABC":
                        client.tokens(dict(sample, messages=d.messages(g, arm, a)))
            master = (
                getattr(run, "pilot_seed", str(c["seed"]))
                if mode == "pilot"
                else secrets.token_hex(32)
            )
            atomic(folder / "seed.json", master)
            allocation = journal.layout(mode, frame, master, proof)
            atomic(folder / "allocation.json", allocation)
            check(len(allocation["slots"]) == run.meta["planned"], "Unexpected schedule length")
            m = dict(
                name=run.id,
                mode=mode,
                studio=run.seal,
                protocol=d.PROTOCOL,
                allocation=digest(allocation),
                sampling=sample,
                planned=run.meta["planned"],
                preflight=dict(history=info, context_verified=True, effective=client.context),
                machine=run.meta["environment"],
                code=run.meta["code"],
                solver=[d.FIRST, d.SECOND],
                server=dict(
                    SERVING,
                    context=client.context,
                    server_sha=run.meta["environment"]["server_sha"],
                ),
                client=run.meta["client"],
                frame=digest({g: [d.instance(a) for a in items] for g, items in frame.items()}),
                assignment=digest(allocation["assignment"]),
                rng="SHA256 e02.v3/master/stream first 64 bits, Python MT19937, analysis NumPy PCG64",
                decision=dict(
                    offline=dict(cap=300, start=True, work_limit=None), pilot=run.meta.get("review")
                ),
                analysis=d.POLICY,
            )
            atomic(folder / "manifest.json", m)
            with journal.Ledger(folder, digest(m), True):
                pass
            atomic(path, dict(manifest=m, sha=digest(m)))
            run.update(archive=digest(m))
            if action == "freeze":
                run.update(state="frozen")
                return
        m = read(folder / "manifest.json")
        seal = digest(m)
        check(
            read(path) == dict(manifest=m, sha=seal)
            and run.status["archive"] == seal
            and m["studio"] == run.seal
            and m["sampling"] == sample
            and m["preflight"]["history"] == info,
            "Manifest or population changed",
        )
        allocation = read(folder / "allocation.json")
        check(
            digest(allocation) == m["allocation"]
            and digest({g: [d.instance(a) for a in items] for g, items in frame.items()})
            == m["frame"]
            and allocation == journal.layout(mode, frame, read(folder / "seed.json"), proof),
            "Allocation changed",
        )
        with journal.Ledger(folder, seal) as db:
            db.m = m
            db.a = allocation
            db.frame = frame
            db.history = index(a for group in history.values() for a in group)
            db.slots = allocation["slots"]
            db.transport = client
            db.pause = run.paused
            db.report_dir = folder / "reports"
            planned = [s["slot"] for s in db.slots]
            markers = folder / "issued"
            check(
                db.order == planned[: len(db.order)]
                and set(db.order)
                == {p.name for p in markers.glob("*") if not p.name.startswith(".")}
                and set(db.events) <= set(db.order) | {"gate"},
                "Dispatch evidence mismatch",
            )
            for k in db.order:
                check(
                    read(markers / k)
                    == dict(manifest=seal, slot=k, sha=db.events[k]["intent"]["sha"]),
                    "Dispatch marker changed",
                )

            def progress(s, e):
                run.progress("generate", s["slot"], len(db.order))
                # Only a checked solver outcome may drive a feasibility expression.
                run.progress_callback(solver=e["scored"]["result"]["status"])

            db.progress = progress
            if action == "reference":
                budget = offline.plan(db)
                check(run.status.get("budget") == budget, "Review the offline budget")
                offline.references(
                    db,
                    budget["approval"],
                    (folder / "references/started.json").exists(),
                    bool(review),
                )
            else:
                engine.run(db, client, client.tok, client.pid, bool(review))
            if len(db.order) != len(planned) or run.paused():
                return
            engine.integrity(db)
            rows = list(engine.rows(db))
            check(all(r["complete"] for r in rows), "Unfinished evidence")
            report.report(db, confirm=mode == "formal")
            out = db.report_dir / db.last[:16]
            summary = dict(
                requests=len(rows),
                tokens=sum(r.get("completion") or 0 for r in rows),
                seconds=sum(r.get("request_s") or 0 for r in rows),
                **{
                    k: sum(bool(r.get(k)) for r in rows)
                    for k in (
                        "json_object_ok",
                        "structure_ok",
                        "spec_ok",
                        "verified_feasible",
                        "demand_scorable",
                        "qualified",
                        "cutoff",
                        "physical_copy",
                    )
                },
            )
            if mode == "formal":
                for arm in "ABC":
                    check(
                        sum(r["arm"] == arm for r in rows) * 3 == len(rows), "Unbalanced schedule"
                    )
            summary["peak_server_rss"] = max((r.get("peak_server") or 0 for r in rows), default=0)
            summary["arms"] = {
                a: dict(
                    planned=len(rows) // 3,
                    qualified=sum(bool(r["qualified"]) for r in rows if r["arm"] == a),
                )
                for a in "ABC"
            }
            summary["cases"] = [
                dict(
                    slot=r["slot"],
                    status=r["status"],
                    qualified=r["qualified"],
                    solver=[public_solve(s) for s in engine.stages_for(db.events[r["slot"]])],
                )
                for r in rows
            ]
            if mode == "pilot":
                diag = read(out / "pilot.json")
                projection = diag["projected"]["0"]["elapsed"]
                summary["budget"] = dict(
                    serial_hours=projection["slow"] / 3600 if projection else None,
                    offline_hours=189,
                    disk_bytes=diag["storage"]["with_backup"]
                    + 2 * diag["storage"]["offline_worst_proxy"],
                )
                summary.update(
                    verdict=diag["verdict"],
                    issues=diag["review"],
                    blocking=diag["blocking"],
                    projected=diag["projected"]["0"]["elapsed"],
                )
            else:
                run.update(budget=offline.plan(db))
                summary["offline_completed"] = len(
                    list((folder / "references").glob("*/result.json"))
                )
                if (out / "inference.json").exists():
                    summary["tests"] = read(out / "inference.json")["tests"]
            run.finish(summary)


DESIGNS = {a.id: a for a in (Repair(), Originality())}
