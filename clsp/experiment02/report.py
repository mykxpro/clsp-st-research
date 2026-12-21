"""Private replication tables and an explicit allowlist for external review."""

import csv
import io
import json
import shutil
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from statistics import mean

from .design import atomic, check, digest, filehash, instance, js, read, sha
from .engine import classify, integrity, rows, stages_for
from .forecast import flow, groups, pilot, scenarios, summary
from .journal import path
from .offline import evidence
from .quality import (
    FEATURES,
    add_hidden,
    benchmark,
    coverage,
    dispersion,
    embedding,
    features,
)
from .solver import combine
from .statistics import analyse


def table(p, records):
    records = list(records)
    headers = list(dict.fromkeys(k for r in records for k in r))
    f = io.StringIO()
    w = csv.DictWriter(f, headers, lineterminator="\n")
    w.writeheader()
    for r in records:
        w.writerow(
            {k: js(v) if isinstance(v, (dict, list)) else v for k, v in r.items()}
        )
    atomic(p, f.getvalue().encode(), True)


def text(p, s):
    atomic(p, s.encode(), True)


def repeats(rows):
    by = defaultdict(Counter)
    for r in rows:
        for k, h in r.get("fp", {}).items():
            by[k, h][r["arm"]] += 1
    for r in rows:
        for k, h in r.get("fp", {}).items():
            c = by[k, h]
            r[k + "_same_arm_others"] = c[r["arm"]] - 1
            r[k + "_other_arms"] = sum(c.values()) - c[r["arm"]]


def distributions(records):
    for by in (
        "arm",
        "arm n",
        "arm target",
        "arm tbo",
        "arm s",
        "arm variability",
        "arm g",
    ):
        for cell, items in groups(records, by.split()):
            for subset in ["all", "qualified"]:
                z = [
                    r
                    for r in items
                    if subset == "all" or r.get("qualified") or r["arm"] == "hidden"
                ]
                for key in (
                    FEATURES
                    + [
                        "nearest_hidden",
                        "in_box",
                        "actual",
                        "production",
                        "capped",
                        "work",
                        "gap",
                        "E",
                    ]
                    + ["delta_" + k for k in FEATURES]
                ):
                    yield dict(
                        **cell,
                        subset=subset,
                        metric=key,
                        **summary([r.get(key) for r in z]),
                    )


def conditional(records):
    for by in ("arm", "arm n", "arm target", "arm tbo", "arm s", "arm variability"):
        for cell, items in groups(records, by.split()):
            for k in (
                "delivery_ok",
                "structure_ok",
                "spec_ok",
                "demand_scorable",
                "model_ready",
                "verified_feasible",
                "qualified",
                "offline_eligible",
            ):
                group = [r for r in items if r["complete"] and r.get(k)]
                yield dict(
                    **cell,
                    condition=k,
                    denominator=len(group),
                    **{
                        outcome: sum(bool(r.get(outcome)) for r in group)
                        for outcome in [
                            "qualified",
                            "optimum",
                            "verified_feasible",
                            "offline_done",
                            "physical_copy",
                            "demand_scorable",
                        ]
                    },
                )


def audit_response(r, e, a):
    # Independent decoder for positive responses. Reject silent changes to numeric values or order.
    result = dict(
        slot=r["slot"],
        arm=r["arm"],
        n=r["n"],
        errors=r["errors"],
        first=r["first_failure"],
        status=r["status"],
    )
    raw = e["response"].get("text")
    if raw is not None:
        result["raw_sha"] = sha(raw)
    if a:
        parsed = instance(a)
        result["parsed_sha"] = sha(parsed)
        independent = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
        check(instance(independent) == parsed, "independent round trip")
        for stage in stages_for(e):
            check(stage["input_sha"] == sha(parsed), "changed solver input")
        result["compared"] = True
    return result


def storage(root, out, completed):
    def size(p):
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())

    fixed = sum(f.stat().st_size for f in root.glob("*.json"))
    journal = (root / "events.sqlite").stat().st_size
    tables = sum(f.stat().st_size for f in out.glob("*.csv"))
    logs = (out / "solver.csv").stat().st_size
    plans = size(out / "benchmarks")
    reports = sum(
        f.stat().st_size for f in out.glob("*") if f.suffix in (".md", ".svg", ".json")
    )
    factor = 2268 / max(1, completed)
    projected = int(fixed * factor + (journal + tables + plans) * factor + reports)
    free = shutil.disk_usage(root).free
    return dict(
        manifests=fixed,
        journal=journal,
        tables=tables,
        solver_subset=logs,
        benchmarks=plans,
        reports=reports,
        offline=size(root / "references"),
        projected=projected,
        with_backup=2 * projected,
        free=free,
        margin=free - 2 * projected,
        offline_worst_proxy=int((plans + logs) * factor),
        method="Linear per-terminal growth including schedule files, plus one report. Offline extra if all eligible. CSV solver logs included in tables.",
    )


def report(db, confirm=False, export=False):
    replay_fault = None
    try:
        integrity(db)
    except ValueError as exc:
        # Never pass a replay failure through to statistical inference.
        if db.m["mode"] != "pilot" or confirm:
            raise
        replay_fault = str(exc)
    m = db.m
    mode = m["mode"]
    records = list(rows(db))
    repeats(records)
    base = out = getattr(db, "report_dir", None) or path(mode, m["name"], True)
    budget = m.get("sampling", {}).get("max_tokens", 8192)
    items = [r for r in records if r["complete"]]
    state = dict(
        mode=mode,
        planned=len(records),
        issued=len(db.order),
        consumed=len(db.order),
        terminal=len(items),
        saved_pending=sum(
            "response" in db.events[s] and "complete" not in db.events[s]
            for s in db.order
        ),
        ambiguous=sum("response" not in db.events[s] for s in db.order),
        unissued=len(records) - len(db.order),
        seal=db.seal,
        head=db.last,
    )
    finalized = state["terminal"] == len(records) and all(
        not r["incident"] or r["resolved"] for r in items
    )
    if confirm:
        check(
            finalized and mode != "pilot",
            "no confirmatory tests for pilot or partial runs",
        )
    # Snapshots are keyed by evidence so an interrupted export cannot look current.
    out = out / db.last[:16]
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    sets, feature = add_hidden(db)
    hidden = {
        cell["g"]: {k: mean(r[k] for r in group) for k in FEATURES}
        for cell, group in groups(feature, ["g"])
    }
    logs = []
    matches = []
    resources = []
    diagnostics = []
    offline = []
    for r in records:
        if not r["issued"]:
            continue
        if not r["complete"]:
            partial = db.events[r["slot"]]
            for stage in stages_for(partial):
                logs.append(
                    dict(
                        slot=r["slot"],
                        arm=r["arm"],
                        **{k: v for k, v in stage.items() if k != "plan"},
                    )
                )
            diagnostics.append(
                dict(
                    slot=r["slot"],
                    arm=r["arm"],
                    n=r["n"],
                    state=r["state"],
                    faults=[k for k in partial if "fault" in k],
                )
            )
            continue
        slot = r["slot"]
        e = db.events[slot]
        g = r["g"]
        arm = r["arm"]
        _, a, d = classify(g, e["response"])
        stages = stages_for(e)
        diagnostics.append(audit_response(r, e, a))
        r["validation_nodes"] = sum(v["nodes"] for v in stages)
        r["validation_build_s"] = sum(v["build_s"] for v in stages)
        r["validation_check_s"] = sum(v["check_s"] for v in stages)
        r["offline_eligible"] = r["status"] == "feasible_unproven"
        r["prompt_sha"] = db.a["prompts"][slot]
        r["request_sha"] = e["intent"]["sha"]
        for k in ["estimate", "headroom", "first", "at"]:
            r[k] = e["intent"][k]
        r["response_at"] = e["response"]["at"]
        r["end_at"] = e["complete"]["at"]
        for sample in e["complete"]["monitor"]["samples"]:
            resources.append(dict(slot=slot, **sample))
        for st in stages:
            logs.append(
                dict(slot=slot, arm=arm, **{k: v for k, v in st.items() if k != "plan"})
            )
        for i, match in enumerate(r.get("scores", {}).get("matches", [])):
            matches.append(
                dict(
                    slot=slot,
                    candidate=i,
                    **match,
                    S60=r["credits"][i],
                    E=r["excess"][i],
                )
            )
        if d is not None:
            sets[g][arm].append((d, r["qualified"], slot))
            last = stages[-1] if stages else {}
            f = features(d, a if r["model_ready"] else None, last.get("check"))
            for k, v in hidden.get(g, {}).items():
                if f.get(k) is not None:
                    f["delta_" + k] = f[k] - v
            if f.get("production_pct") is not None:
                f["load_minus_target_pp"] = f["production_pct"] - r["target"]
                f["low_load"] = f["load_minus_target_pp"] < -1
            feature.append(
                dict(
                    **{
                        k: r[k]
                        for k in [
                            "slot",
                            "g",
                            "n",
                            "arm",
                            "tbo",
                            "s",
                            "variability",
                            "target",
                            "qualified",
                        ]
                    },
                    work=r["work"] if stages else None,
                    gap=last.get("gap"),
                    E=r.get("E"),
                    **f,
                )
            )
        r["offline_done"] = False
        if r["verified_feasible"]:
            strongest = combine(a, stages)
            chosen = stages[-1]
            root = db.root / "references" / slot
            if (root / "result.json").exists():
                job = read(root / "job.json")
                check(
                    job["validation"] == digest(stages)
                    and job["manifest"] == db.seal
                    and job["slot"] == slot
                    and job["policy"] == m["decision"]["offline"],
                    "job provenance",
                )
                ans = evidence(root, job, stages)
                strongest = ans["combined"]
                if strongest["stage"] == "offline":
                    chosen = ans["solve"]
                offline.append(
                    dict(
                        slot=slot,
                        **strongest,
                        improvement=ans["improvement"],
                        elapsed=ans["elapsed"],
                        work=ans["solve"]["work"],
                        solver_gap=ans["solve"]["gap"],
                        code=ans["solve"]["code"],
                    )
                )
                r["offline_done"] = True
            r["reference_status"] = strongest["status"]
            case = benchmark(
                g,
                a,
                chosen,
                dict(
                    slot=slot,
                    manifest=db.seal,
                    request=r["request_sha"],
                    response=sha(e["response"]["text"]),
                ),
            )
            atomic(out / "benchmarks" / (slot + ".json"), dict(case, best=strongest))
    projection, svg = embedding(feature)
    if svg:
        text(out / "space.svg", svg)
    atomic(out / "embedding.json", projection)
    table(out / "features.csv", feature)
    table(out / "distributions.csv", distributions(feature))
    if mode != "pilot":
        table(
            out / "matched_space.csv",
            coverage(feature, projection, db.a["streams"]["matching"]),
        )
        table(out / "dispersion.csv", dispersion(sets, db.a["streams"]["matching"]))
        table(out / "conditional.csv", conditional(records))
    table(
        out / "repeats.csv",
        (
            dict(
                slot=r["slot"],
                arm=r["arm"],
                signature=k,
                historical=r["matches"][k],
                within=r[k + "_same_arm_others"],
                across=r[k + "_other_arms"],
            )
            for r in items
            for k in r["fp"]
        ),
    )
    table(
        out / "slots.csv",
        (
            {
                k: v
                for k, v in r.items()
                if k not in ("scores", "seed", "matches_all", "credits", "excess")
            }
            for r in records
        ),
    )
    table(out / "solver.csv", logs)
    table(out / "offline.csv", offline)
    table(out / "originality.csv", matches)
    table(out / "resources.csv", resources)
    table(out / "diagnostics.csv", diagnostics)
    flow_rows = list(flow(records))
    table(out / "flow.csv", flow_rows)
    atomic(
        out / "environment.json",
        dict(machine=m["machine"], code=m["code"], preflight=m["preflight"]),
    )
    atomic(out / "coverage.json", state)
    atomic(out / "scenarios.json", scenarios(budget))
    intro = f"""# Experiment 02 · {mode} · {"complete" if finalized else "partial"}

## Request flow

{state["planned"]} planned, {state["issued"]} issued or possibly dispatched, {len(items)} terminal, {state["unissued"]} unissued. {state["ambiguous"]} ambiguous. {state["saved_pending"]} saved responses pending processing.

Arm | Planned | Terminal | Delivered | Object | Structure | Spec | Ready | Feasible | Optimal | Copies | Qualified | Scorable | Offline
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
"""
    for r in flow_rows:
        if r["by"] == "arm":
            intro += (
                " | ".join(
                    str(r[k])
                    for k in "arm planned terminal delivery_ok json_object_ok structure_ok spec_ok model_ready verified_feasible optimum physical_copy qualified demand_scorable offline_done".split()
                )
                + "\n"
            )
    intro += """
Flow counts use terminal records. Unissued slots have no outcome. See flow.csv for all factors and known denominators.
Only optimisation with a proof establishes an optimum. Initial difficulty is censored at the work or time limits. Explicit closing stock rows preclude direct timing comparisons with the historical audit.
"""
    if mode == "pilot":
        diag, cells = pilot(records, storage(db.root, out, len(items)), budget)
        if replay_fault:
            diag["verdict"] = "BLOCKED"
            diag["blocking"].append(
                "Replay failure at or before "
                + db.order[-1]
                + " — investigate saved stages and parser"
            )
        diag["wave1"] = db.events.get("gate", {})
        diag["fixture_hashes"] = {g: v["sha256"] for g, v in db.a["fixtures"].items()}
        atomic(out / "pilot.json", diag)
        table(out / "forecast.csv", cells)
        # A template is never an approval. Keep the completed review outside regenerated reports.
        atomic(
            out / "decision-template.json",
            dict(
                pilot=m["name"],
                manifest=db.seal,
                head=db.last,
                pilot_sha=digest(diag),
                rationale="",
                pilot_reviewed=False,
                no_open_faults=False,
                timeout_s=1200,
                serial_hours=None,
                offline_hours=None,
                disk_bytes=None,
                offline=dict(cap=300, start=True, work_limit=None),
            ),
        )
        intro += (
            f"\n## {diag['verdict']}\n\n"
            + diag["caveat"]
            + "\n\n"
            + js(diag["blocking"] + diag["review"])
            + "\n\nBalanced projections and upper scenarios are in pilot.json. Wave-specific cells are in forecast.csv. No hypothesis tests.\n"
        )
    if confirm:
        stats = analyse(records, db.a["streams"], mode)
        atomic(out / "inference.json", stats)
        intro += (
            "\n## "
            + (
                "Synthetic rehearsal only"
                if mode == "mock"
                else "Complete formal design"
            )
            + "\n\n"
        )
        for k, v in stats["tests"].items():
            intro += f"- {k} {js(v)}\n"
        intro += """
H1 compares B−A yield in percentage points. H2 compares scorable B credit to 0.20 under 108 configuration draws. H3 compares paired B−C credit. Positive H3 favours lower resemblance in C.
See inference.json for C−B yield, scorability, ties, missing-score bounds and negative control A. Credit is not a copying rate. Inconclusive tests cannot establish equivalence.
Intervals are unadjusted percentile sensitivity to configuration composition on a fixed grid. Coverage and PCA are exploratory.
"""
    text(out / "report.md", intro)
    text(out / "dictionary.md", DICTIONARY)
    if export:
        names = [
            "report.md",
            "dictionary.md",
            "flow.csv",
            "coverage.json",
            "scenarios.json",
        ]
        if confirm:
            names += ["inference.json"]
        if mode == "pilot":
            names += [
                "pilot.json",
                "forecast.csv",
                "resources.csv",
                "diagnostics.csv",
                "slots.csv",
            ]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for name in names:
                archive.writestr(zipfile.ZipInfo(name), (out / name).read_bytes())
            archive.writestr(
                zipfile.ZipInfo("review.sha256"),
                "".join(filehash(out / n) + "  " + n + "\n" for n in names),
            )
        atomic(out / "review.zip", buf.getvalue(), True)
    text(
        out / "checksums.sha256",
        "".join(
            filehash(p) + "  " + str(p.relative_to(out)) + "\n"
            for p in sorted(out.rglob("*"))
            if p.is_file() and p.name != "checksums.sha256"
        ),
    )
    return dict(state, report=str(out.relative_to(base.parents[1])))


DICTIONARY = """# Reading the evidence

Regenerate locally with the matching checkout and manifest using verify-run, then export. Keep the study journal private. Only review.zip is intended for sharing.
Blank or null means unavailable or inapplicable. Zero is observed or a genuinely skipped time. Times use UTC or monotonic seconds, byte counts are unscaled, token counts are provider totals, reasoning is a subset. Non-streaming gives no TTFT, decode rate or separate queue duration.
Slots include every planned row. Flags are independent. Diagnostics are indexed from zero. Historical match keys are exact, with consistent product permutations for physical and full. Repetition counts exclude self. Shape ignores a single global scale.
Resource samples are boundary plus 1 s. Memory is process RSS or host available. Neither is additive. CPU and pressure proxy are host percentages. Thermal and Metal counters are unavailable. Stage resource checks describe machine time, separate from computer telemetry. First-call time includes cold request effects, excluding launcher model load.
Solver tables give raw codes, counts, bounds, work units, nodes, gaps and verification residuals. Offline gaps are absolute and relative to absolute objective, undefined at zero unless closed. Scorable matrices retain exact scaled integral distances and candidate credits times 60 in originality. Candidate order is private. E is the other-four mean minus candidate distance.
Features use units per product-period, early 1–4, late 5–20, population CV per positive row and SD of total period demand. Production is processing-weighted demand divided by summed capacity. Setup burden uses one setup per positive cell divided by capacity. EOQ is sqrt(2 setup cost × mean demand / holding). Implied TBO averages EOQ divided by mean. EOQ load adds setup time × total demand / EOQ to production, capped sensitivity limits setups by positive periods. Actual load includes checked setups. Rates are fractions unless labelled pct or pp. Low load is descriptive below target minus one point. Deltas subtract within-group hidden means.
Exploratory PCA uses complete records with hidden population means and SD. Nearest distance and box membership use original standardized coordinates. Work and gaps are overlays only. Dispersion uses all within-set pairs and 1,000 uniform subsets matched to the smallest count capped at four. Shape divides each matrix by its own total. Matched space uses the mean range across standardized active features on complete records. For unequal counts the sensitivity resamples 1,000 subsets. Missing sets below two skip matched dispersion only. Scope 0 denotes both pilot waves. Forecast uses 252 times nine means and 84 times 27 means. Slow uses cell maxima, not a confidence bound.
"""
