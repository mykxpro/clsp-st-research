"""Sequential collection, reconciliation and offline replay of individual observations."""

import time
from collections import Counter

from .design import FIRST, SAMPLING, SECOND, check, digest, instance, js
from .environment import CAP, Monitor, sample, tokens, utc, verified_server
from .inference import Local, telemetry
from .journal import render
from .originality import fingerprints, score
from .parse import assess, solver_input
from .solver import recheck, solve


def body(db, s):
    msg = render(s, db.frame, db.a["assignment"])
    check(digest(msg) == db.a["prompts"][s["slot"]], "prompt mismatch")
    return dict(db.m.get("sampling", SAMPLING), messages=msg, seed=s["seed"])


def classify(g, r):
    flags, a, d = assess(g, r.get("text"), r.get("finish"), r.get("failure"))
    if flags["model_ready"]:
        check(instance(solver_input(a)) == instance(a), "numerical mutation")
    return dict(flags=flags, input=instance(a) if a else None), a, d


def derive(db, s, a, d, flags, stages):
    g = s["g"]
    fp = fingerprints(a, d)
    matches = {k: v in db.history[k] for k, v in fp.items()}
    novelty = not matches["physical"] if a else None
    status = stages[-1]["status"] if stages else "skipped"
    verified = status in ("optimal", "feasible_unproven") if stages else None
    qualified = all(
        [flags[k] for k in ("delivery_ok", "json_object_ok", "structure_ok", "spec_ok")]
        + [novelty, verified]
    )
    scores = {}
    if d is not None and db.m["mode"] != "pilot":
        scores = score(d, db.frame[g], db.a["assignment"][g])
    return dict(
        fp=fp,
        matches=matches,
        novel_physical=novelty,
        verified_feasible=verified,
        qualified=qualified,
        status=status,
        scores=scores,
    )


def stages_for(e):
    return [e[k]["result"] for k in ("solve1", "solve2") if k in e]


def integrity(db):
    for s in db.slots[: len(db.order)]:
        slot = s["slot"]
        e = db.events[slot]
        intent = e["intent"]
        check(
            body(db, s) == intent["body"] and digest(intent["body"]) == intent["sha"],
            "wire mismatch",
        )
        if "response" not in e:
            check(len(e) == 1, "missing response")
            continue
        parsed, a, d = classify(s["g"], e["response"])
        if "parsed" not in e:
            check("complete" not in e, "missing parse")
            continue
        check(parsed == e["parsed"]["result"], "parse mismatch")
        stages = stages_for(e)
        for i, r in enumerate(stages, 1):
            check(
                parsed["flags"]["model_ready"]
                and r["stage"] == i
                and r["settings"] == (FIRST if i == 1 else SECOND)
                and (i == 1 or stages[0]["status"] == "unresolved"),
                "solver policy",
            )
            recheck(a, r)
            check(r["status"] != "solver_error", "solver fault")
        if "complete" in e:
            check("scored" in e, "missing scores")
        if "scored" in e:
            check(
                len(stages)
                == int(parsed["flags"]["model_ready"])
                + int(bool(stages) and stages[0]["status"] == "unresolved"),
                "missing solve",
            )
            check(
                e["scored"]["result"] == derive(db, s, a, d, parsed["flags"], stages),
                "score mismatch",
            )


def unstable(mon):
    return (
        mon["min_available"] < 2**30
        or mon["swap_delta"] > 2**30
        or min(r["free"] for r in mon["samples"]) < 5 * 2**30
    )


def step(
    db,
    s,
    transport,
    tok=None,
    pid=None,
    review=False,
    solver=solve,
    clock=time.monotonic,
):
    slot = s["slot"]
    e = db.events[slot]
    began = clock()
    persistence = 0
    live = db.m["mode"] != "mock"
    if "complete" in e:
        return

    def add(k, v):
        nonlocal persistence
        t = clock()
        db.add(slot, k, v)
        persistence += clock() - t

    def timed(k, fn):
        t = clock()
        v = fn()
        add(k, dict(result=v, seconds=clock() - t))

    with Monitor(pid) as mon:
        resumed = bool(e)
        if not e:
            check(transport is not None, "unissued")
            wire = body(db, s)
            scoped = getattr(db, "transport", None)
            ids = (
                scoped.tokens(wire)
                if scoped
                else tokens(tok, wire["messages"])
                if tok
                else None
            )
            estimate = len(ids) if tok else None
            if live:
                check(
                    (
                        transport is scoped and pid == scoped.verify()
                        if scoped
                        else isinstance(transport, Local) and pid == verified_server()
                    )
                    and tok
                    and sample()["free"] >= 5 * 2**30
                    and sample()["available"] >= 2**30,
                    "live guard",
                )
            else:
                check(
                    not isinstance(transport, Local), "mock may not use live transport"
                )
            add(
                "intent",
                dict(
                    at=utc(),
                    initial=mon.data[0],
                    body=wire,
                    sha=digest(wire),
                    estimate=estimate,
                    token_sha=digest(ids) if tok else None,
                    headroom=(scoped.context if scoped else CAP)
                    - wire["max_tokens"]
                    - estimate
                    if tok
                    else None,
                    first=s["order"] == 1,
                    cold_state="first scheduled request, model separately loaded"
                    if s["order"] == 1
                    else "subsequent; process may have restarted",
                    server_pid=pid,
                ),
            )
            t = clock()
            reply = transport(wire)
            add("response", dict(**reply, at=utc(), request_s=clock() - t))
        if "response" not in e:
            check(
                review,
                "ambiguous dispatch. Investigate then explicitly consume without retry.",
            )
            add(
                "response", dict(failure="dispatch_ambiguous", at=utc(), request_s=None)
            )
        r = e["response"]
        if "usage" not in e:
            add(
                "usage",
                telemetry(
                    r,
                    e["intent"]["estimate"],
                    r["request_s"],
                    tok,
                    db.m.get("sampling", SAMPLING)["max_tokens"],
                ),
            )
        t = clock()
        parsed, a, d = classify(s["g"], r)
        if "parsed" not in e:
            add("parsed", dict(result=parsed, seconds=clock() - t))
        if a:
            import json
            from decimal import Decimal

            original = json.loads(r["text"], parse_int=Decimal, parse_float=Decimal)
            check(instance(original) == instance(a), "parser mutated input")
        if parsed["flags"]["model_ready"]:
            for stage in (1, 2):
                k = "solve" + str(stage)
                if k not in e:
                    starts = [key for key in e if key.startswith("begin" + k)]
                    check(
                        not starts or review,
                        "interrupted solve requires reviewed restart",
                    )
                    add(
                        "begin" + k + str(len(starts)),
                        dict(utc=utc(), restart=bool(starts)),
                    )
                    try:
                        timed(k, lambda stage=stage: solver(a, stage))
                    except Exception as exc:
                        add(
                            "fault" + k + str(len(starts)),
                            dict(utc=utc(), error=type(exc).__name__),
                        )
                        raise
                result = e[k]["result"]
                recheck(a, result)
                check(result["status"] != "solver_error", "solver anomaly")
                if result["status"] != "unresolved":
                    break
        if "scored" not in e:
            try:
                timed(
                    "scored",
                    lambda: derive(db, s, a, d, parsed["flags"], stages_for(e)),
                )
            except Exception as exc:
                add(
                    "score_fault" + str(len(e)),
                    dict(utc=utc(), error=type(exc).__name__),
                )
                raise
    metrics = mon.summary()
    incident = r.get("failure") or (
        "configuration_mismatch"
        if e["usage"]["discrepancy"]
        else "resources"
        if live and (unstable(metrics) or any(x["server"] is None for x in mon.data))
        else None
    )
    add(
        "complete",
        dict(
            at=utc(),
            elapsed=clock() - began if not resumed else None,
            segment_s=clock() - began,
            persistence_s=persistence,
            resumed=resumed,
            monitor=metrics,
            incident=incident,
            bytes_before_commit=sum(len(js(v).encode()) for v in e.values()),
        ),
    )


def wave1(db):
    slots = db.slots[:27]
    events = db.events
    check(
        len(slots) == 27
        and set(Counter((s["arm"], s["n"]) for s in slots).values()) == {3}
        and all("complete" in events[s["slot"]] for s in slots),
        "incomplete wave",
    )
    issues = []
    for n in (10, 20, 30):
        flags = [
            (s["arm"], events[s["slot"]]["parsed"]["result"]["flags"])
            for s in slots
            if s["n"] == n
        ]
        if not any(
            f["final_present"] and f["delivery_ok"] and f["json_object_ok"]
            for a, f in flags
        ):
            issues.append(f"no usable finals N={n}")
        for arm in "ABC":
            if all(f["cutoff"] for a, f in flags if a == arm):
                issues.append(f"all cutoffs {arm}{n}")
    return issues


def run(
    db,
    transport=None,
    tok=None,
    pid=None,
    review=False,
    solver=solve,
    clock=time.monotonic,
):
    integrity(db)
    for s in db.slots:
        if getattr(db, "pause", lambda: False)():
            break
        slot = s["slot"]
        e = db.events.get(slot, {})
        if not e and not transport:
            break
        if s["order"] == 28 and db.m["mode"] == "pilot":
            gate = db.events["gate"]
            if "wave1" not in gate:
                integrity(db)
                db.add("gate", "wave1", dict(at=utc(), issues=wave1(db), issued=27))
            if gate["wave1"]["issues"] and "review" not in gate:
                check(review, "review wave 1 before continuation")
                db.add("gate", "review", utc())
                review = False
        # A reviewed stop cannot authorise a subsequent, as yet unseen incident.
        if not e:
            review = False
        step(db, s, transport, tok, pid, review, solver, clock)
        e = db.events[slot]
        if hasattr(db, "progress"):
            db.progress(s, e)
        fault = e["complete"]["incident"]
        if fault and "resolved" not in e:
            check(fault != "configuration_mismatch", "configuration mismatch. Blocked.")
            check(review, "paused after " + fault + " " + slot)
            db.add(slot, "resolved", utc())
            review = False
    integrity(db)


def rows(db):
    for s in db.slots:
        e = db.events.get(s["slot"], {})
        c = e.get("complete", {})
        row = dict(
            **s,
            issued="intent" in e,
            response_obtained="response" in e and not e["response"].get("failure"),
            complete=bool(c),
            state=next(reversed(e), "never_dispatched"),
        )
        if "parsed" in e:
            row.update(e["parsed"]["result"]["flags"])
        if "scored" in e:
            v = e["scored"]["result"]
            row.update(v)
            row.update({k: w for k, w in v["scores"].items() if k != "matches"})
        r = e.get("response", {})
        row.update(
            {
                k: r.get(k)
                for k in (
                    "request_s",
                    "prompt",
                    "completion",
                    "total",
                    "reasoning",
                    "finish",
                    "failure",
                )
            }
        )
        if row["issued"] and "response" not in e:
            row["state"] = "dispatch_ambiguous"
        row.update(e.get("usage", {}))
        row.update(
            {
                k: c.get(k)
                for k in (
                    "elapsed",
                    "persistence_s",
                    "resumed",
                    "incident",
                    "bytes_before_commit",
                )
            }
        )
        if c:
            row.update(
                peak_client=c["monitor"]["peak"]["client"],
                peak_server=c["monitor"]["peak"]["server"],
                swap_delta=c["monitor"]["swap_delta"],
                min_available=c["monitor"]["min_available"],
            )
            stages = stages_for(e)
            row.update(
                parse_s=e["parsed"]["seconds"],
                score_s=e["scored"]["seconds"],
                stage1_s=stages[0]["runtime_s"] if stages else 0,
                stage2_s=stages[1]["runtime_s"] if len(stages) == 2 else 0,
                validation_s=sum(
                    e["solve" + str(r["stage"])]["seconds"] for r in stages
                ),
                work=sum(r["work"] for r in stages),
                optimum=row["status"] == "optimal",
                physical_copy=row["matches"].get("physical"),
                resolved="resolved" in e,
            )
        yield row
