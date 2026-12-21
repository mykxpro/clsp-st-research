"""Recheck immutable checkpoints, join the two passes, write eligibility and audit aggregates."""

import csv
import json
import statistics as st
from collections import Counter

from measure import METHODS, stats, utilisation_summary
from source import (
    OUT,
    case,
    compact,
    design,
    dump,
    factors,
    mapping,
    require,
    sha,
    table,
)
from validate import EXTENDED, VERSION, verify


def read(name):
    with (OUT / (name + ".csv")).open() as fp:
        return list(csv.DictReader(fp))


def allplans(mp):
    for folder, x in sorted(mp.items()):
        a, end, ot = case(folder)
        first = None
        for stage, params in [("plans", VERSION["parameters"]), ("extended", EXTENDED)]:
            if first and first["status"] != "unresolved":
                break
            r = json.loads((OUT / stage / (x + ".json")).read_bytes())
            key = sha(
                compact(
                    [{**VERSION, "parameters": params}, a, end, ot, x, folder]
                ).encode()
            )
            require(r["key"] == key and r["ttm"] == x, x)
            plan = r.pop("plan")
            if plan:
                metrics = verify(a, plan, r["incumbent"])
                require(metrics == {k: r[k] for k in metrics}, x)
                require(
                    abs(metrics["end_inventory"] - sum(end)) < 1e-5,
                    "terminal inventory",
                )
            require(
                bool(plan)
                == r["plan_verified"]
                == (r["status"] in ["optimal", "feasible_unproven"]),
                x,
            )
            if first is None:
                first = r
        extra = first is not r
        yield dict(
            **r,
            stage="extended" if extra else "plans",
            first_status=first["status"],
            cumulative_s=r["runtime_s"] + (first["runtime_s"] if extra else 0),
            cumulative_work=r["work"] + (first["work"] if extra else 0),
        )


def main():
    mp = design(mapping())
    plans = list(allplans(mp))
    table("feasibility_results", plans)
    sol = {p["ttm"]: p for p in plans}
    util = []
    for row in read("measures"):
        z = {
            k: float(v)
            if k
            not in [
                "ttm",
                "configuration",
                "rep",
                "variability",
                "setup_level",
                "floor_match",
            ]
            else v
            for k, v in row.items()
        }
        z["target_pct"] = int(z["target_pct"])
        z["actual"] = sol[z["ttm"]].get("actual_pct")
        for key in METHODS:
            z[key + "_error_pp"] = (
                z[key] - z["target_pct"] if z[key] is not None else None
            )
        util.append(z)
    table("utilisation_analysis", util)
    table("utilisation_summary", utilisation_summary(util))
    catalogue = []
    eligible = []
    for r in read("group_distances"):
        g = r["configuration"]
        members = sorted(x for x in mp.values() if x[:-1] == g)
        values = [z for z in util if z["configuration"] == g]
        ok = sum(sol[x]["plan_verified"] for x in members)
        opt = sum(sol[x]["status"] == "optimal" for x in members)
        capacities = {z["capacity_period"] for z in values}
        require(len(capacities) == 1 and len(members) == 5, g)
        distinct = int(r["distinct"])
        entry = factors(members[0])
        del entry["rep"]
        entry.update(
            design_setup=11 if g[4] == "1" else 43,
            published_cv=0.35 if g[2] == "1" else 0.59,
            constant_capacity=capacities.pop(),
            **{x[-1]: sol[x]["folder"] for x in members},
            ttm_ids=members,
            verified=ok,
            optimal=opt,
            mean_row_cv=st.mean(v["mean_row_cv"] for v in values),
            mean_tbo=st.mean(v["mean_tbo"] for v in values),
            **{k: v for k, v in r.items() if k != "configuration"},
        )
        catalogue.append(entry)
        eligible.append(
            {
                "configuration": g,
                "mapped": len(members),
                "compatible": len(values),
                "demand_distinct": distinct,
                "feasible": ok,
                "optimal": opt,
                "eligible": distinct == ok == 5,
                "reason": "complete" if distinct == ok == 5 else "inspect records",
                "unverified": [x for x in members if not sol[x]["plan_verified"]],
            }
        )
    table("configuration_catalogue", catalogue)
    table("eligibility_report", eligible)
    resources = []
    for n in (10, 20, 30):
        z = [p for p in plans if p["n"] == n]
        sizes = [v for v in read("json_sizes") if int(v["n"]) == n]
        summary = {
            "products": n,
            "n": len(z),
            "verified": sum(p["plan_verified"] for p in z),
            "optimal": sum(p["status"] == "optimal" for p in z),
            "solver_total_s": sum(p["cumulative_s"] for p in z),
        }
        for key in [
            "compact_tokens",
            "spaces_tokens",
            "pretty_tokens",
            "compact_bytes",
            "pretty_bytes",
        ]:
            vals = [int(v[key]) for v in sizes]
            summary.update(
                {
                    key + "_min": min(vals),
                    key + "_max": max(vals),
                    key + "_mean": st.mean(vals),
                }
            )
        for key in ["cumulative_s", "cumulative_work", "gap", "nodes", "actual_pct"]:
            vals = [p[key] for p in z if p.get(key) != None]
            summary.update(
                {
                    key + "_median": st.median(vals),
                    key + "_max": max(vals),
                    key + "_mean": st.mean(vals),
                }
            )
        resources.append(summary)
    table("resources", resources)
    cross = read("cross_configuration")
    z = [p for p in cross if p["within"] == "False"]
    groups = []
    for name, q in [
        ("all_cross", z),
        (
            "same_suffix",
            [
                p
                for p in z
                if p["different_factors"] == "1" and p["same_suffix"] == "True"
            ],
        ),
        (
            "different_suffix",
            [
                p
                for p in z
                if p["different_factors"] == "1" and p["same_suffix"] == "False"
            ],
        ),
    ]:
        for field in ("distance", "late_r", "zero_mask_r", "aligned_quartet_match"):
            row = stats([float(v[field]) for v in q])
            if field.endswith("_r"):
                row["cv"] = None
            groups.append(dict(group=name, metric=field, **row))
    table("dependence", groups)
    loo = read("leave_one_out")
    pairs = read("similarity_analysis")
    by_level = []
    for code in "12":
        for size in "123":
            a = [v for v in pairs if v["configuration"][1:3] == size + code]
            b = [v for v in loo if v["configuration"][1:3] == size + code]
            by_level.append(
                dict(
                    n_products=int(size) * 10,
                    code=code,
                    **stats([float(v["distance"]) for v in a]),
                    median_margin=st.median(float(v["nearest_margin"]) for v in b),
                    mean_absolute_excess=st.mean(abs(float(v["excess"])) for v in b),
                )
            )
    table("distance_strata", by_level)
    summary = dict(
        scope="historical audit only",
        inference_requests=0,
        references_selected=0,
        source_dirs=len(mapping()),
        source_prns=len(read("prn_checks")),
        archive_equal=True,
        x_series=len(mp),
        x_prns=11 * len(mp),
        configurations=len(catalogue),
        eligible=sum(v["eligible"] for v in eligible),
        first_status=Counter(p["first_status"] for p in plans),
        final_status=Counter(p["status"] for p in plans),
        final_verified=sum(p["plan_verified"] for p in plans),
        solver_total_s=sum(p["cumulative_s"] for p in plans),
        solver_version=VERSION["gurobi"],
        model_hash=VERSION["model_sha256"],
        settings="settings.json",
        within_pairs=len(pairs),
        cross_equal_size_pairs=len(z),
        loo_queries=len(loo) // 4,
        design_floor_matches=sum(v["floor_match"] == "True" for v in util),
        design_nearest_matches=sum(
            v["round_capacity"] == v["capacity_period"] for v in util
        ),
        utilisation_all=[v for v in utilisation_summary(util) if v["target"] == "all"],
        resources=resources,
        eligibility_rule="Five mapped, physically compatible, distinct demand matrices up to row order, each with a verified feasible plan.",
        design_interpretation="floor(90*N*(1+s0/(100*tau))/u) with u in fractions. Exact fit, historical generator unknown.",
        publication_sha256="bffe0851ce6e0f831ae5d2c00324651111da021330251a9eb21e6908566b1118",
        publication_doi="10.1287/mnsc.35.3.353",
        dependence="No complete demand reuse detected. Streams and independence unverified.",
        inference="Historical four-neighbour diagnostic only. No experimental references chosen.",
        **json.loads((OUT / "descriptive.json").read_bytes()),
    )
    dump(OUT / "audit_summary.json", summary)
    print(summary["first_status"], summary["final_status"], summary["eligible"])


if __name__ == "__main__":
    main()
