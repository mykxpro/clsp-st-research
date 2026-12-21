"""Descriptive audit. No sampling, inference requests or constructed instances."""

import json
import math
import os
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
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


def stats(values):
    z = np.asarray(values, dtype=float).ravel()
    lo, q1, med, q3, hi = np.percentile(z, [0, 25, 50, 75, 100])
    return {
        "n": len(z),
        "min": lo,
        "q1": q1,
        "median": med,
        "q3": q3,
        "max": hi,
        "mean": z.mean(),
        "sd": z.std(),
        "cv": z.std() / z.mean() if z.mean() else None,
        "distinct": len(np.unique(z)),
        "zeros": int((z == 0).sum()),
        "noninteger": int((z != np.floor(z)).sum()),
    }


def arrays(a):
    d = np.array(a["demand"])
    s, h, f = [np.array(a[k]) for k in ("setup_time", "holding_cost", "setup_cost")]
    return d, s, h, f


def inferred_capacity(n, tbo, setup, target):
    # Reconstructed design values, independently of observed workload and capacity.
    exact = Fraction(n * 90 * (100 * tbo + setup), tbo * target)
    return math.floor(exact), float(exact)


def measures(x, a):
    d, s, h, f = arrays(a)
    k = factors(x)
    n = len(s)
    tau = k["tbo"]
    u = k["target_pct"]
    s0 = 11 if x[4] == "1" else 43
    floor, ideal = inferred_capacity(n, tau, s0, u)
    cap = sum(a["capacity"])
    v = a["capacity"][0]
    w = np.array(a["production_time"]) @ d.sum(axis=1)
    mu = d.mean(axis=1)
    eoq = np.sqrt(2 * f * mu / h)
    tbo = eoq / mu
    batches = d.sum(axis=1) / eoq
    pos = (d > 0).sum(axis=1)

    def rate(count):
        return 100 * (w + s @ count) / cap

    def cycles(width):
        # Non-overlapping windows anchored at the first positive demand after each lot.
        out = []
        for row, t in zip(d, width):
            next_due = count = 0
            for j, value in enumerate(row):
                if value and j >= next_due:
                    count += 1
                    next_due = j + int(t)
            out.append(count)
        return out

    def reorder():
        # Integer demands met in whole periods. One setup for as many EOQs as needed at a stockout.
        ns = []
        for row, q in zip(d, eoq):
            stock = lots = 0
            for qty in row:
                if qty > stock + 1e-8:
                    stock += math.ceil((qty - stock) / q - 1e-10) * q
                    lots += 1
                stock -= qty
            ns.append(lots)
        return ns

    corr = lambda m: float(np.corrcoef(m)[np.triu_indices(len(m), 1)].mean())
    result = dict(
        ttm=x,
        **k,
        workload=int(w),
        capacity_period=v,
        capacity_sum=cap,
        design_float=ideal,
        floor_capacity=floor,
        round_capacity=round(ideal),
        floor_match=all(c == floor for c in a["capacity"]),
        mean_eoq=eoq.mean(),
        mean_tbo=tbo.mean(),
        mean_tbo_at100=np.sqrt(2 * f / h / 100).mean(),
        mean_setup=s.mean(),
        setup_per_positive_pct=100 * (s @ pos) / cap,
        nominal=100 * w / cap,
        lfl=rate(pos),
        design=100 * n * 90 * (1 + s0 / (100 * tau)) / v,
        design100=100 * n * 100 * (1 + s0 / (100 * tau)) / v,
        continuous=rate(batches),
        capped=rate(np.minimum(pos, batches)),
        ceil=rate(np.ceil(batches - 1e-10)),
        nearest=rate(np.floor(batches + 0.5)),
        coded_20=rate(np.full(n, 20 / tau)),
        coded_active=rate(pos / tau),
        coded_batches100=rate(d.sum(axis=1) / (100 * tau)),
        window=rate(cycles(np.full(n, tau))),
        rounded_window=rate(cycles(np.maximum(1, np.floor(tbo + 0.5)))),
        stockout=rate(reorder()),
        zero_count=int((d == 0).sum()),
        demand_cv=d.std() / d.mean(),
        mean_row_cv=(d.std(axis=1) / mu).mean(),
        mean_product_corr=corr(d),
        corr_after4=corr(d[:, 4:]),
        early_mean=d[:, :4].mean(),
        later_mean=d[:, 4:].mean(),
        cost_ratio=(f / h).mean(),
        lag1=float(np.corrcoef(d[:, 4:-1].ravel(), d[:, 5:].ravel())[0, 1]),
    )
    return result


METHODS = [
    "nominal",
    "lfl",
    "design",
    "design100",
    "continuous",
    "capped",
    "ceil",
    "nearest",
    "coded_20",
    "coded_active",
    "coded_batches100",
    "window",
    "rounded_window",
    "stockout",
    "actual",
]


def utilisation_summary(rows):
    for group in (0, 75, 85, 95):
        for k in METHODS:
            z = [
                a
                for a in rows
                if (not group or a["target_pct"] == group) and a.get(k) is not None
            ]
            if not z:
                continue
            y = np.array([r[k] for r in z])
            e = y - [r["target_pct"] for r in z]
            yield {
                "target": group or "all",
                "method": k,
                "n": len(e),
                "mean_pct": y.mean(),
                "bias_pp": e.mean(),
                "mae_pp": np.abs(e).mean(),
                "rmse_pp": np.sqrt((e**2).mean()),
                "min_error_pp": e.min(),
                "max_error_pp": e.max(),
                "max_abs_pp": np.abs(e).max(),
                "within_1pp": int((np.abs(e) <= 1 + 1e-10).sum()),
            }


def parameters(xs):
    groups = defaultdict(list)
    for x, (a, end, ot) in xs.items():
        d, s, h, f = arrays(a)
        fields = {key: np.ravel(v) for key, v in a.items() if isinstance(v, list)}
        fields.update(
            terminal_inventory=np.array(end),
            overtime_cost=np.array([ot]),
            setup_holding_ratio=f / h,
            tbo_observed=np.sqrt(2 * f / h / d.mean(axis=1)),
            demand_mean_by_product=d.mean(axis=1),
            demand_row_cv=d.std(axis=1) / d.mean(axis=1),
            setup_vs_workload_pct=100 * s * (d > 0).sum(axis=1) / d.sum(axis=1),
        )
        for key, v in fields.items():
            groups[(key, x[:-1])].append(v)
    allv = defaultdict(list)
    means = defaultdict(list)
    pooled = defaultdict(list)
    for (key, g), vectors in sorted(groups.items()):
        z = np.concatenate(vectors)
        m = [v.mean() for v in vectors]
        yield dict(
            scope="configuration",
            group=g,
            field=key,
            **stats(z),
            distinct_vectors=len({v.tobytes() for v in vectors}),
            sd_rep_means=np.std(m),
            mean_position_sd=np.std(vectors, axis=0).mean(),
        )
        allv[key].append(z)
        means[key].append(z.mean())
        pooled[key].append(np.std(m))
    for k in allv:
        yield dict(
            scope="all_cells", group="X", field=k, **stats(np.concatenate(allv[k]))
        )
        yield dict(scope="between_config_means", group="X", field=k, **stats(means[k]))
        yield dict(
            scope="within_config_sd_of_rep_means",
            group="X",
            field=k,
            **stats(pooled[k]),
        )


def distances(a, b, ties=False):
    a, b = np.asarray(a), np.asarray(b)
    require(a.shape == b.shape, "different dimensions")
    cost = cdist(a, b, "cityblock")
    i, j = linear_sum_assignment(cost)
    minimum = int(cost[i, j].sum())
    denom = int(a.sum() + b.sum())
    # No demand in either input means identical matrices but an undefined normalisation.
    value = Fraction(minimum, denom) if denom else None
    tied = False
    if ties:
        for r, c in zip(i, j):
            saved = cost[r, c]
            cost[r, c] = np.inf
            rr, cc = linear_sum_assignment(cost)
            tied = cost[rr, cc].sum() == minimum
            cost[r, c] = saved
            if tied:
                break
    return value, minimum, denom, j.tolist(), bool(tied)


def credit(d):
    require(len(d) > 1 and None not in d, "undefined normalisation")
    low = min(d)
    ties = d.count(low)
    return [(Fraction(int(v == low), ties), (sum(d) - v) / (len(d) - 1) - v) for v in d]


def signatures(a):
    d, _s, _h, _f = arrays(a)
    p = a["production_time"]
    rows = sorted(map(tuple, d.tolist()))
    divisor = math.gcd(*map(int, d.ravel())) or 1
    physical = sorted(zip(a["demand"], p, a["setup_time"], a["initial_inventory"]))
    complete = sorted(
        zip(
            a["demand"],
            p,
            a["setup_time"],
            a["initial_inventory"],
            a["setup_cost"],
            a["holding_cost"],
        )
    )
    return {
        "ordered_demand": a["demand"],
        "row_permuted": rows,
        "global_scale": [[v // divisor for v in r] for r in rows],
        "row_scales": sorted([v // (math.gcd(*r) or 1) for v in r] for r in rows),
        "physical": [physical, a["capacity"]],
        "full": [complete, a["capacity"]],
        "ordered_full": a,
        "capacity": a["capacity"],
        "setup_time": a["setup_time"],
        "setup_cost": a["setup_cost"],
        "holding": a["holding_cost"],
        "production": p,
        "setup_multiset": sorted(a["setup_time"]),
        "cost_multiset": sorted(a["setup_cost"]),
        "holding_multiset": sorted(a["holding_cost"]),
        "early_mask": (d[:, :4] == 0).astype(int).tolist(),
        "variable_block": list(
            zip(a["holding_cost"], a["setup_cost"], a["setup_time"])
        ),
    }


def similarity(xs):
    by = defaultdict(list)
    sig = defaultdict(lambda: defaultdict(list))
    rows = Counter()
    catalog = []
    pairs = []
    loo = []
    access = {}
    for x, (a, _, _) in xs.items():
        by[x[:-1]].append(x)
        rows.update(map(tuple, a["demand"]))
        v = signatures(a)
        v["setup_ranks"] = [
            ([5, 8, 11, 14, 17] if x[4] == "1" else [21, 32, 43, 54, 65]).index(z)
            for z in a["setup_time"]
        ]
        v["cost_ranks"] = [
            {
                "1": [25, 37, 50, 62, 75],
                "2": [100, 150, 200, 250, 300],
                "4": [400, 600, 800, 1000, 1200],
            }[x[3]].index(z)
            for z in a["setup_cost"]
        ]
        access[x] = {k: sha(compact(val).encode()) for k, val in v.items()}
        for k, h in access[x].items():
            sig[k][h].append(x)
    table(
        "duplicate_analysis",
        (
            {
                "feature": k,
                "sha256": h,
                "count": len(ids),
                "configurations": len({x[:-1] for x in ids}),
                "members": ids,
            }
            for k, g in sig.items()
            for h, ids in g.items()
        ),
    )
    table(
        "reuse_summary",
        (
            {
                "feature": k,
                "unique": len(g),
                "repeated_groups": sum(len(ids) > 1 for ids in g.values()),
                "records_in_repeated_groups": sum(
                    len(ids) for ids in g.values() if len(ids) > 1
                ),
                "within_groups_reusing": sum(
                    len({access[x][k] for x in xx}) < 5 for xx in by.values()
                ),
            }
            for k, g in sig.items()
        ),
    )
    for g, xx in sorted(by.items()):
        mat = {}
        for x, y in combinations(sorted(xx), 2):
            a, b = (np.asarray(xs[i][0]["demand"]) for i in [x, y])
            value, num, den, idx, tied = distances(a, b, True)
            require(value is not None, g)
            mat[x, y] = mat[y, x] = value
            norm = cdist(a / a.sum(), b / b.sum(), "cityblock")
            rr, cc = linear_sum_assignment(norm)
            pairs.append(
                {
                    "configuration": g,
                    "left": x,
                    "right": y,
                    "numerator": num,
                    "denominator": den,
                    "distance": float(value),
                    "unaligned": np.abs(a - b).sum() / den,
                    "shape_distance": norm[rr, cc].sum() / 2,
                    "assignment_tied": tied,
                    "paired_rows_1based": [i + 1 for i in idx],
                    "scale_match": access[x]["global_scale"]
                    == access[y]["global_scale"],
                }
            )
        for x in xx:
            yy = [y for y in xx if y != x]
            ds = [mat[x, y] for y in yy]
            z = sorted(ds)
            scores = credit(ds)
            require(
                sum(r[0] for r in scores) == 1 and sum(r[1] for r in scores) == 0, x
            )
            for y, (hit, ex) in zip(yy, scores):
                loo.append(
                    {
                        "configuration": g,
                        "query": x,
                        "hypothetical_label": y,
                        "distance": float(mat[x, y]),
                        "nearest_ties": ds.count(z[0]),
                        "nearest_margin": float(z[1] - z[0]),
                        "credit": float(hit),
                        "excess": float(ex),
                    }
                )
        group = [float(v) for v in mat.values()]
        catalog.append(
            {
                "configuration": g,
                "distinct": len({access[x]["row_permuted"] for x in xx}),
                "min_distance": min(group),
                "mean_distance": np.mean(group),
                "max_distance": max(group),
            }
        )
    table("similarity_analysis", pairs)
    table("leave_one_out", loo)
    return catalog, {
        "unique_rows": len(rows),
        "reused_rows": sum(n > 1 for n in rows.values()),
        "assignment_ties": sum(p["assignment_tied"] for p in pairs),
        "queries_tied": sum(z["nearest_ties"] > 1 for z in loo) // 4,
        "distances": stats([p["distance"] for p in pairs]),
        "margins": stats([p["nearest_margin"] for p in loo[::4]]),
        "loo_mean_credit": np.mean([p["credit"] for p in loo]),
        "loo_mean_excess": np.mean([p["excess"] for p in loo]),
    }


def cross(xs):
    # All pairs of equal dimensions. No comparison across different numbers of items.
    for n in "123":
        xx = [x for x in xs if x[1] == n]
        a = np.array([xs[x][0]["demand"] for x in xx])
        series = a[:, :, 4:].reshape(len(a), -1)
        low_to_high = np.where(
            np.array([x[2] == "1" for x in xx])[:, None], (series - 75) * 4, series
        )
        corr = np.corrcoef(series)
        masks = np.corrcoef((a[:, :, :4] == 0).reshape(len(a), -1))
        for i, j in combinations(range(len(xx)), 2):
            x, y = xx[i], xx[j]
            dist = distances(a[i], a[j])[0]
            yield {
                "n": int(n) * 10,
                "left": x,
                "right": y,
                "within": x[:-1] == y[:-1],
                "same_suffix": x[-1] == y[-1],
                "same_variability": x[2] == y[2],
                "different_factors": sum(v != w for v, w in zip(x[1:6], y[1:6])),
                "distance": float(dist),
                "late_r": corr[i, j],
                "zero_mask_r": masks[i, j],
                "aligned_quartet_match": (
                    low_to_high[i] // 4 == low_to_high[j] // 4
                ).mean(),
            }


def stream_screen(xs):
    # A common stream across different sizes could repeat the first ten rows.
    # Convert the two late-period supports into 50 comparable integer bins.
    prefixes = []
    mask = []
    vectors = []
    ids = []
    for x, (a, _, _) in xs.items():
        d, s, h, f = arrays(a)
        late = d[:10, 4:]
        bins = late - 75 if x[2] == "1" else late // 4
        prefixes.append(bins.ravel())
        mask.append((d[:10, :4] == 0).ravel())
        vectors.append(np.concatenate([h[:10], s[:10], f[:10]]))
        ids.append(x)
    for name, z in [
        ("demand_bins", prefixes),
        ("early_zero_mask", mask),
        ("unscaled_cost_and_setup", vectors),
    ]:
        scores = 1 - cdist(z, z, "hamming")
        ix = np.triu_indices(len(z), 1)
        high = np.argmax(scores[ix])
        i, j = ix[0][high], ix[1][high]
        yield {
            "feature": name,
            "first_rows": 10,
            "pairs": len(ix[0]),
            "equal_prefixes": int((scores[ix] == 1).sum()),
            "mean_match_rate": scores[ix].mean(),
            "highest_match": scores[i, j],
            "left": ids[i],
            "right": ids[j],
        }


def token_sizes(xs):
    import tokenizers

    default = (
        Path.home()
        / ".cache/huggingface/hub/models--mlx-community--gpt-oss-20b-MXFP4-Q4/snapshots/f356f2747216d7e98fee755df25987459fc19089"
    )
    path = Path(os.environ.get("TTM_TOKENIZER", default))
    t = tokenizers.Tokenizer.from_file(str(path / "tokenizer.json"))
    info = {
        "tokenizer_sha256": sha((path / "tokenizer.json").read_bytes()),
        "snapshot": path.name,
        "context_config": json.loads((path / "config.json").read_bytes()).get(
            "max_position_embeddings"
        ),
        "tokenizers": tokenizers.__version__,
    }
    sizes = []
    for x, (a, _, _) in xs.items():
        row = {"ttm": x, "n": a["num_products"]}
        for name, value in [
            ("compact", compact(a)),
            ("spaces", json.dumps(a)),
            ("pretty", json.dumps(a, indent=2)),
            ("demand", compact(a["demand"])),
        ]:
            row[name + "_bytes"] = len(value.encode())
            row[name + "_tokens"] = len(t.encode(value, add_special_tokens=False).ids)
        sizes.append(row)
    table("json_sizes", sizes)
    return info


if __name__ == "__main__":
    mp = design(mapping())
    xs = {x: case(f) for f, x in sorted(mp.items())}
    table("parameter_statistics", parameters(xs))
    supports = []
    for key, index in [
        ("setup_time", 4),
        ("setup_cost", 3),
        ("holding_cost", 0),
        ("production_time", 0),
        ("demand", 2),
    ]:
        for level in sorted({x[index] for x in xs}):
            vals = np.concatenate(
                [np.ravel(a[key]) for x, (a, _, _) in xs.items() if x[index] == level]
            )
            for value, count in sorted(Counter(vals).items()):
                supports.append(
                    {
                        "field": key,
                        "digit": index,
                        "code": level,
                        "value": value,
                        "count": count,
                        "fraction": count / len(vals),
                    }
                )
    table("support_frequencies", supports)
    table("measures", (measures(x, a) for x, (a, e, ot) in xs.items()))
    table(
        "product_metrics",
        (
            {
                "ttm": x,
                "product": i + 1,
                "demand": int(row.sum()),
                "mean": row.mean(),
                "cv": row.std() / row.mean(),
                "zeros": int((row == 0).sum()),
                "holding": h,
                "setup_time": s,
                "setup_cost": f,
                "ratio": f / h,
                "eoq": math.sqrt(2 * f * row.mean() / h),
                "tbo": math.sqrt(2 * f / (row.mean() * h)),
            }
            for x, (a, _, _) in xs.items()
            for i, (row, s, h, f) in enumerate(zip(*arrays(a)))
        ),
    )
    periods = []
    levels = []
    for k in "12":
        z = np.vstack([a["demand"] for x, (a, _, _) in xs.items() if x[2] == k])
        for j in range(20):
            periods.append(dict(code=k, period=j + 1, **stats(z[:, j])))
        for block, d in [
            ("all", z),
            ("early", z[:, :4]),
            ("late", z[:, 4:]),
            ("positive", z[z > 0]),
        ]:
            levels.append(dict(code=k, block=block, **stats(d)))
    table("period_profiles", periods)
    table("demand_profiles", levels)
    catalog, summary = similarity(xs)
    table("group_distances", catalog)
    table("cross_configuration", cross(xs))
    table("stream_screen", stream_screen(xs))
    dump(OUT / "descriptive.json", dict(**summary, tokenizer=token_sizes(xs)))
