"""Case-level paired analysis. Descriptive only until the frozen formal design is complete."""

import csv
import json
from collections import Counter, defaultdict
from math import comb, sqrt
from statistics import mean, median, quantiles, stdev, variance

from clsp.instances import fixed_parameters_match, input_digest

from . import design as d
from . import solver
from .study import atomic, current, status


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k / n
    mid = p + z * z / (2 * n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [max(0, (mid - half) / (1 + z * z / n)), min(1, (mid + half) / (1 + z * z / n))]


def mcnemar(b, c):
    n = b + c
    return min(1, 2 * sum(comb(n, k) for k in range(min(b, c) + 1)) / 2**n) if n else 1.0


def holm(p, q):
    if p > q:
        return holm(q, p)[::-1]
    return min(1, 2 * p), min(1, max(2 * p, q))


def fisher3(table):
    """Two-sided conditional probability ordering over all fixed-margin 3 by 2 tables."""
    totals = [sum(row) for row in table]
    k = sum(row[0] for row in table)
    a, b, c = totals

    def weight(i, j):
        return comb(a, i) * comb(b, j) * comb(c, k - i - j)

    observed = weight(table[0][0], table[1][0])
    tail = 0
    for i in range(max(0, k - b - c), min(k, a) + 1):
        for j in range(max(0, k - i - c), min(k - i, b) + 1):
            w = weight(i, j)
            if w <= observed:
                tail += w
    return tail / comb(sum(totals), k)


def generation_summary(rows):
    saved = [r for r in rows if r.get("outcome") == "saved"]
    solved = [r for r in saved if r["status"] in ("feasible", "infeasible")]
    u = [r["utilisation_pct"] for r in saved]
    elapsed = [r["seconds"] for r in rows if r.get("seconds") is not None]
    n = sum("request_id" in r for r in rows)
    valid = sum(bool(r.get("valid_json")) for r in rows)
    feasible = sum(r["status"] == "feasible" for r in solved)
    joint = sum(r["status"] == "feasible" and r["target"] for r in solved)
    truncated = sum(r["outcome"] == "truncated" for r in rows)
    q = quantiles(u, n=4, method="inclusive") if len(u) > 1 else []
    return {
        "planned": len(rows),
        "started": n,
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
        "saved": len(saved),
        "valid_json": valid,
        "unresolved_or_pending": len(saved) - len(solved),
        "infeasible": len(solved) - feasible,
        "target_per_saved": sum(r["target"] for r in saved) / len(saved) if saved else None,
        "valid_json_per_request": valid / n if n else None,
        "structural": len(saved),
        "within_ranges": sum(bool(r.get("domain")) for r in saved),
        "structural_per_request": len(saved) / n if n else None,
        "solved": len(solved),
        "feasible": feasible,
        "feasible_per_solved": feasible / len(solved) if solved else None,
        "joint": joint,
        "joint_per_request": joint / n if n else None,
        "target": sum(r["target"] for r in saved),
        "shortages": sum(r["first_margin"] < 0 for r in saved),
        "unique_physical": len({r["physical"] for r in saved}),
        "truncated": truncated,
        "token_limit_rate": truncated / n if n else None,
        "timed": len(elapsed),
        "mean_seconds": mean(elapsed) if elapsed else None,
        "mean_pct": mean(u) if u else None,
        "median_pct": median(u) if u else None,
        "sd_pp": stdev(u) if q else None,
        "variance_pp2": variance(u) if q else None,
        "iqr_pp": q[2] - q[0] if q else None,
    }


def quality(original, cap, ref):
    a = d.candidate(original, cap)
    m = d.metrics(a)
    old = original["capacity"]
    diff = [abs(x - y) for x, y in zip(old, cap, strict=True)]
    maximum = max(v / c for v, c in zip(diff, old))
    fixed = fixed_parameters_match(a, original)
    joint = m["target"] and fixed
    excess = None
    if joint and ref.get("status") == "optimal":
        excess = 100 * (maximum - ref["distortion"])
        if excess < -1e-5:
            raise ValueError("Negative excess. Audit reference and input identity.")
    return {
        "joint": joint,
        "final_capacity": cap,
        "target": m["target"],
        "utilisation_pct": m["utilisation_pct"],
        "deviation_pp": m["deviation_pp"],
        "fixed": fixed,
        "setup_equal": a["setup_time"] == original["setup_time"],
        "total_change": sum(cap) - sum(old),
        "max_change": maximum,
        "normalised_l1": sum(diff) / sum(old),
        "excess_pp": excess,
    }


def case_rows(study, s):
    generation = []
    calls = []
    outcomes = []
    refs = []
    for row in study.spec["slots"]:
        key = row["case"]
        c = s["cases"].get(key)
        info = dict(
            study=study.spec["study"], kind=study.spec["kind"], seed=study.spec["seed"], **row
        )
        r = c["solves"][c["initial"]] if c and c["initial"] else {}
        if study.spec["kind"] != "historical":
            g = s["generations"].get(key, {"outcome": "unstarted"})
            generation.append(
                {
                    **info,
                    **g,
                    **(c["metrics"] if c else {}),
                    "status": r.get("status"),
                    "original_solve": r or None,
                }
            )
        if not c or r.get("status") != "infeasible":
            continue
        info.update(
            digest=c["digest"],
            physical=c["metrics"]["physical"],
            initial_target=c["metrics"]["target"],
        )
        path = study.folder / "references" / (key + ".json")
        ref = json.loads(path.read_bytes()) if path.exists() else {"status": "pending"}
        if path.exists() and (
            ref["input_digest"] != c["digest"] or ref["model_version"] != solver.MODEL_VERSION
        ):
            raise ValueError("Reference mismatch")
        refs.append({**info, **ref})
        for arm, b in c["branches"].items():
            branch = dict(info, arm=arm)
            st = status(b)
            if arm != "A" and st == "ready":
                try:
                    study.preview(key, arm, s)
                except (ValueError, OSError):
                    st = "feedback_unresolved"
            for call in b["calls"]:
                calls.append(
                    {
                        **branch,
                        **call,
                        "input_record": c["solves"][call["input_solve"]],
                        "solve": c["solves"].get(call.get("result_solve")),
                    }
                )
            done = st in ("feasible", "exhausted")
            out = dict(
                branch,
                status=st,
                calls=len(b["calls"]),
                recovered=st == "feasible" if done else None,
                joint=False if st == "exhausted" else None,
                first_call=st == "feasible" and len(b["calls"]) == 1,
                valid=sum("proposal" in p for p in b["calls"]),
                truncated=sum(p["outcome"] == "truncated" for p in b["calls"]),
                reference=ref["status"],
                minimum=ref["distortion"] if ref["status"] == "optimal" else None,
                attainable=ref["status"] in ("optimal", "attainable"),
            )
            if st == "feasible":
                result = current(c, b)
                if (
                    input_digest(d.candidate(c["original"], result["capacity"]))
                    != result["input_digest"]
                ):
                    raise ValueError("Feasible input mismatch")
                out.update(quality(c["original"], result["capacity"], ref))
            outcomes.append(out)
    return {"generation": generation, "calls": calls, "outcomes": outcomes, "references": refs}


def rates(rows):
    resolved = [x for x in rows if x["recovered"] is not None]
    k = sum(x["recovered"] for x in resolved)
    j = sum(x["joint"] for x in resolved)
    n = len(rows)
    return dict(
        eligible=n,
        resolved=len(resolved),
        unresolved=n - len(resolved),
        recovered=k,
        joint=j,
        confirmed_per_eligible=k / n if n else None,
        joint_per_eligible=j / n if n else None,
        recovered_per_resolved=k / len(resolved) if resolved else None,
        wilson95_resolved=wilson(k, len(resolved)),
        first_call=sum(x["first_call"] for x in rows),
        **{v: sum(x[v] for x in rows) for v in ("calls", "valid", "truncated")},
    )


def quality_summary(rows):
    out = {
        "feasible": len(rows),
        "fixed_verified": sum(r["fixed"] for r in rows),
        "unchanged_setup": sum(r["setup_equal"] for r in rows),
        "on_target": sum(r["target"] for r in rows),
    }
    for name in (
        "utilisation_pct",
        "deviation_pp",
        "total_change",
        "max_change",
        "normalised_l1",
        "minimum",
        "excess_pp",
    ):
        xs = [r[name] for r in rows if r.get(name) is not None]
        out[name] = {"n": len(xs), "mean": mean(xs) if xs else None}
    return out


def paired(rows, formal=False):
    by = defaultdict(dict)
    for r in rows:
        by[r["case"]][r["arm"]] = r
    result = {}
    for left, right in [("C", "A"), ("B", "A"), ("C", "B")]:
        both = [
            (case[left], case[right])
            for case in by.values()
            if all(case[a]["recovered"] is not None for a in (left, right))
        ]
        ct = Counter((x["recovered"], y["recovered"]) for x, y in both)
        n = len(both)
        b, c = ct[True, False], ct[False, True]
        diffs = [
            100 * (x["max_change"] - y["max_change"]) for x, y in both if x["joint"] and y["joint"]
        ]
        r = {
            "n": n,
            "missing": len(by) - n,
            "both": ct[True, True],
            "left_only": b,
            "right_only": c,
            "neither": ct[False, False],
            "difference_pp": 100 * (b - c) / n if n else None,
            "both_joint": len(diffs),
            "mean_paired_max_change_difference_pp": mean(diffs) if diffs else None,
        }
        if formal and n:
            r["exact_p"] = mcnemar(b, c)
        result[left + "-" + right] = r
    if formal and by:
        x, y = result["B-A"], result["C-B"]
        if "exact_p" in x and "exact_p" in y:
            x["holm_p"], y["holm_p"] = holm(x["exact_p"], y["exact_p"])
    return result


def summary(study, tables):
    gen = tables["generation"]
    groups = defaultdict(list)
    sizes = defaultdict(list)
    for r in gen:
        groups[f"{r['label']} {r['products']}x{r['periods']}"].append(r)
        sizes[f"{r['products']}x{r['periods']}"].append(r)
    cells = {name: generation_summary(rows) for name, rows in sorted(groups.items())}
    rows = tables["outcomes"]
    # Select by scheduled order, independently of outcomes or actual execution order.
    seen = {}
    reps = [r for r in rows if seen.setdefault(r["physical"], r["case"]) == r["case"]]
    full = study.spec["kind"] == "formal" and all(
        r["outcome"] in ("invalid_schema", "invalid_json", "truncated")
        or r["status"] in ("feasible", "infeasible")
        for r in gen
    )
    full = full and not any(g.get("model_mismatch") for g in gen)
    ready = (
        full
        and bool(reps)
        and not any(r.get("model_mismatch") or r.get("delivery_uncertain") for r in tables["calls"])
        and all(r["recovered"] is not None for r in reps)
    )

    def arms(items):
        return {arm: rates([r for r in items if r["arm"] == arm]) for arm in d.ARMS}

    rq1 = {
        "all_requests": arms(rows),
        "representatives": arms(reps),
        "target_attainable": arms([r for r in rows if r["attainable"]]),
        "initially_on": arms([r for r in rows if r["initial_target"]]),
        "initially_off": arms([r for r in rows if not r["initial_target"]]),
    }
    sensitivity = {}
    refs = tables["references"]
    for p in (5, 10, 20, 30, 50, None):
        unlimited = p is None

        def possible(r, limit=p):
            if r["status"] == "impossible":
                return False
            if r["status"] in ("optimal", "attainable"):
                if limit is None or 100 * r["distortion"] <= limit + 1e-7:
                    return True
                if r["status"] == "optimal":
                    return False
            return None

        values = [possible(r) for r in refs]
        sensitivity["unrestricted" if unlimited else str(p)] = dict(
            n=len(refs),
            possible=values.count(True),
            unknown=values.count(None),
            **{
                arm: sum(
                    1
                    for r in rows
                    if r["arm"] == arm
                    and r["joint"]
                    and (unlimited or 100 * r["max_change"] <= p + 1e-7)
                )
                for arm in d.ARMS
            },
        )
    stats = {
        "study": study.spec["study"],
        "kind": study.spec["kind"],
        "replications": study.spec["replications"],
        "planned_historical_branches": study.spec["planned_historical_branches"],
        "generation": cells,
        "generation_by_size": {k: generation_summary(v) for k, v in sorted(sizes.items())},
        "generation_total": generation_summary(gen),
        "rq1": rq1,
        "rq2_sensitivity": sensitivity,
        "rq3_representatives": paired(reps, ready),
        "all_request_pairs": paired(rows),
        "inference": "formal" if ready else "descriptive only",
        "rq2_quality": {
            a: quality_summary([r for r in rows if r["arm"] == a and r["recovered"]])
            for a in d.ARMS
        },
        "model_mismatches": sum(bool(r.get("model_mismatch")) for r in gen + tables["calls"]),
        "reference_counts": dict(Counter(r["status"] for r in refs)),
    }
    if full:
        table = [[v["joint"], v["started"] - v["joint"]] for v in cells.values()]
        stats["generation_exploratory"] = {
            "rows": list(cells),
            "columns": ["joint", "other"],
            "table": table,
            "fisher_exact_p": fisher3(table),
        }
    return stats


def export(study):
    with study.lock() as state:
        tables = case_rows(study, state)
        report = summary(study, tables)
        dest = study.folder / "exports"
        atomic(dest / "summary.json", report)
        for name, rows in tables.items():
            fields = list(dict.fromkeys(k for row in rows for k in row)) or ["study", "case"]
            with (dest / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                writer.writeheader()
                for r in rows:
                    writer.writerow(
                        {
                            k: json.dumps(v, ensure_ascii=False)
                            if isinstance(v, (dict, list))
                            else v
                            for k, v in r.items()
                        }
                    )
        return report
