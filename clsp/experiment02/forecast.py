"""Engineering summaries. Pilot outcomes cannot be used for hypothesis tests."""

from collections import Counter, defaultdict
from statistics import mean

import numpy as np


def scenarios(limit=8192):
    return dict(
        pilot_completion_limit=54 * limit,
        formal_completion_limit=2268 * limit,
        stage1_hours=2268 * 6 / 3600,
        both_hours=2268 * 41 / 3600,
        offline_hours={
            str(p): {str(t): 2268 * p / 100 * t / 3600 for t in (60, 300, 600)}
            for p in (0, 25, 50, 75, 100)
        },
    )


def summary(values):
    z = [float(x) for x in values if x is not None]
    return (
        dict(
            total=len(values),
            observed=len(z),
            mean=mean(z),
            median=float(np.median(z)),
            p90=float(np.quantile(z, 0.9)),
            maximum=max(z),
        )
        if z
        else dict(total=len(values), observed=0)
    )


def groups(rows, keys):
    sets = defaultdict(list)
    for r in rows:
        sets[tuple(r.get(k) for k in keys)].append(r)
    for v, z in sets.items():
        yield dict(zip(keys, v)), z


def flow(rows):
    for by in (
        "",
        "arm",
        "n",
        "target",
        "arm n",
        "arm n target",
        "tbo",
        "s",
        "variability",
        "wave",
        "wave arm n",
    ):
        for cell, items in groups(rows, by.split()):
            completed = [r for r in items if r["complete"]]
            stats = dict(
                planned=len(items),
                issued=sum(r["issued"] for r in items),
                terminal=len(completed),
            )
            for k in "response_obtained final_present delivery_ok cutoff json_object_ok structure_ok spec_ok model_ready verified_feasible optimum physical_copy qualified demand_scorable offline_eligible offline_done".split():
                count = sum(bool(r.get(k)) for r in completed)
                stats[k] = count
                stats[k + "_known"] = sum(r.get(k) is not None for r in completed)
                stats[k + "_pct_terminal"] = (
                    100 * count / len(completed) if completed else None
                )
            stats["issues"] = dict(
                Counter(
                    k
                    for r in completed
                    for k in set([e[0] for e in r["errors"]] + [r["status"]])
                )
            )
            yield dict(by=by or "all", **cell, **stats)


def pilot(rows, storage, limit=8192):
    complete = [r for r in rows if r["complete"]]
    cells = []
    forecasts = {}
    issues = []
    faults = []
    if len(complete) != 54:
        issues.append("incomplete")
    for r in rows:
        if r["state"] == "dispatch_ambiguous" or (
            r.get("incident") and not r.get("resolved")
        ):
            faults.append(r["slot"] + " investigate dispatch, deployment or resources")
        if (
            r["issued"]
            and not r["complete"]
            and ("fault" in r["state"] or r["state"].startswith("beginsolve"))
        ):
            faults.append(r["slot"] + " verify unfinished evidence")
        if (
            r.get("cutoff")
            or r.get("incident")
            or r.get("resumed")
            or r.get("finish") == "unexpected"
        ):
            issues.append(r["slot"] + " review finish/recovery")
    for cell, z in groups(complete, ["arm", "n"]):
        if not any(r["model_ready"] for r in z):
            issues.append(str(cell) + " no solver input")
        if not any(r["demand_scorable"] for r in z):
            issues.append(str(cell) + " no score")
    if not any(r["verified_feasible"] for r in complete):
        issues.append("no live verified plan to inspect")
    for wave in (1, 2, 0):
        subset = [r for r in complete if wave == 0 or wave == r["wave"]]
        expected = 54 if wave == 0 else 27
        out = {}
        for k in "prompt completion total request_s elapsed stage1_s stage2_s validation_s score_s parse_s persistence_s bytes_before_commit peak_client peak_server swap_delta min_available".split():
            metrics = []
            for by in (["arm", "n"], ["arm", "n", "target"]):
                stats = []
                for cell, z in groups(subset, by):
                    stat = summary([r.get(k) for r in z])
                    stats.append(stat)
                    cells.append(dict(**cell, scope=wave, metric=k, **stat))
                metrics.append(stats)
            ok = (
                len(subset) == expected
                and all(x["observed"] == x["total"] for x in metrics[0])
                and list(map(len, metrics)) == [9, 27]
            )
            summed = k not in (
                "peak_client",
                "peak_server",
                "swap_delta",
                "min_available",
            )
            if ok and summed:
                out[k] = dict(
                    point=252 * sum(x["mean"] for x in metrics[0]),
                    crosscheck=84 * sum(x["mean"] for x in metrics[1]),
                    slow=252 * sum(x["maximum"] for x in metrics[0]),
                )
                if k in ("elapsed", "request_s"):
                    out[k]["hours"] = out[k]["point"] / 3600
            elif ok:
                out[k] = summary([r[k] for r in subset])
            else:
                out[k] = None
        forecasts[str(wave)] = out
    if any(v is None for v in forecasts["0"].values()):
        issues.append("incomplete cells or missing telemetry")
    trend = {}
    for k in ("request_s", "peak_client", "peak_server", "swap_delta", "min_available"):
        values = [r.get(k) for r in complete if r["n"] == 30]
        trend[k] = values
        if (
            None not in values
            and len(values) == 18
            and k in ("request_s", "peak_server", "peak_client")
            and mean(values[9:]) > 1.3 * mean(values[:9])
        ):
            issues.append("N30 wave deterioration " + k)
    if sum(r.get("swap_delta") or 0 for r in complete) > 2**30:
        issues.append("swap growth")
    if storage["with_backup"] >= storage["free"]:
        issues.append("disk margin")
    return dict(
        verdict="BLOCKED" if faults else "REVIEW" if issues else "TECHNICALLY READY",
        review=issues,
        blocking=faults,
        projected=forecasts,
        trend_n30=trend,
        storage=storage,
        ceilings=scenarios(limit),
        network_queue=None,
        caveat="Non-streaming request time includes queue and network. Six observations per cell cannot establish rare-event or long-run stability. No launch approval.",
    ), cells
