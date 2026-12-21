"""Descriptive feature-space coverage. No result or identifier enters the PCA fit."""

import math
import random
from collections import defaultdict
from fractions import Fraction
from itertools import combinations

import numpy as np

from .design import check, factors, instance, sha
from .originality import distance
from .parse import assess
from .solver import verify

FEATURES = [
    "level",
    "product_cv",
    "early_zero",
    "late_zero",
    "implied_tbo",
    "setup_burden",
    "eoq",
]


def features(d, a=None, plan=None):
    z = np.array(d, float)
    if not np.isfinite(z).all() or z.max() > 1e100:
        return dict(undefined="unsafe magnitude")
    mu = z.mean(1)
    nz = mu > 0
    cv = [float(v / m) if m else None for v, m in zip(z.std(1), mu)]
    r = dict(
        level=float(z.mean()),
        early=float(z[:, :4].mean()),
        late=float(z[:, 4:].mean()),
        early_zero=float((z[:, :4] == 0).mean()),
        late_zero=float((z[:, 4:] == 0).mean()),
        product_cv=float(np.mean([x for x in cv if x is not None]))
        if any(nz)
        else None,
        per_product_cv=cv,
        zero_rows=int((~nz).sum()),
        temporal_sd=float(z.sum(0).std()),
        repeated_rows=len(z) - len(set(map(tuple, d))),
    )
    if a is None:
        return dict(r, undefined="incomplete or unsafe economics")
    cap = sum(map(float, a["capacity"]))
    if not cap:
        return dict(r, undefined="zero capacity")
    p, s, f, h = [
        np.array(a[k], float)
        for k in ("production_time", "setup_time", "setup_cost", "holding_cost")
    ]
    work = float(p @ z.sum(1))
    pos = (z > 0).sum(1)
    r.update(
        production=work / cap,
        setup_burden=float(s @ pos) / cap,
        actual=plan["actual_pct"] / 100 if plan else None,
    )
    if not nz.all() or min(f) <= 0 or min(h) <= 0:
        r.update(undefined="zero mean, setup or holding cost")
    else:
        q = np.sqrt(2 * f * mu / h)
        counts = z.sum(1) / q
        r.update(
            implied_tbo=float((q / mu).mean()),
            order_quantities=q.tolist(),
            eoq=(work + float(s @ counts)) / cap,
            capped=(work + float(s @ np.minimum(pos, counts))) / cap,
        )
    for k in ("production", "setup_burden", "eoq", "capped", "actual"):
        if r.get(k) is not None:
            r[k + "_pct"] = 100 * r[k]
    return r


def benchmark(g, a, r, provenance):
    text = """Minimise total setup and end-of-period inventory holding costs on one machine.
Choose continuous nonnegative production and stock and a binary setup per product and period.
Opening stock plus production minus demand equals closing stock in each period.
Start and finish with zero stock. No shortages, overtime or setup carryover.
Production requires a setup in that period. Charge setup cost once per setup and holding cost per unit of closing stock.
In each period the sum of production quantity times unit processing time and setup times for active setups cannot exceed capacity.
Demand rows are products, columns chronological periods. Product vectors follow row order. Capacity is per period.
Numerical data
""" + instance(a)
    raw = text.split("Numerical data\n", 1)[1]
    flags, b, _ = assess(g, raw)
    check(
        flags["model_ready"]
        and instance(b) == instance(a)
        and sha(raw) == r["input_sha"],
        "benchmark mismatch",
    )
    check(
        verify(b, r["plan"], r["objective"], r["bound"], r["status"] == "optimal")
        == r["check"],
        "export plan",
    )
    return dict(problem=text, instance_json=raw, evidence=r, provenance=provenance)


def dispersion(groups, seed):
    rng = random.Random(seed)
    out = []
    for g, sets in sorted(groups.items()):
        cache = {}
        for subset in ("all", "qualified"):
            selected = {
                arm: [z for z in sets[arm] if subset == "all" or z[1]]
                for arm in ["hidden", "A", "B", "C"]
            }
            m = min(4, *map(len, selected.values()))
            for arm, records in selected.items():
                n = len(records)
                ds = np.zeros((n, n, 2))
                for i, j in combinations(range(n), 2):
                    a, b = records[i], records[j]
                    key = (a[2], b[2])
                    if key not in cache:
                        cache[key] = [
                            float(Fraction(distance(a[0], b[0], normal)["d"]))
                            for normal in (False, True)
                        ]
                    ds[i, j] = ds[j, i] = cache[key]

                def measure(indices, ds=ds):
                    return ds[np.ix_(indices, indices)].sum((0, 1)) / (
                        len(indices) * (len(indices) - 1)
                    )

                full = measure(list(range(n))) if n > 1 else (None, None)
                matched = (None, None)
                if m >= 2:
                    if m == n:
                        matched = full
                    else:
                        subsets = [
                            tuple(sorted(rng.sample(range(n), m))) for _ in range(1000)
                        ]
                        averages = {t: measure(list(t)) for t in set(subsets)}
                        matched = np.mean([averages[t] for t in subsets], axis=0)
                out.append(
                    dict(
                        g=g,
                        subset=subset,
                        arm=arm,
                        n=n,
                        pairs=n * (n - 1) // 2,
                        matched_n=m,
                        skipped=m < 2,
                        full=full[0],
                        shape=full[1],
                        matched=matched[0],
                        matched_shape=matched[1],
                    )
                )
    return out


def embedding(rows):
    valid = [r for r in rows if all(r.get(k) is not None for k in FEATURES)]
    hist = [r for r in valid if r["arm"] == "hidden"]
    if len(hist) < 3:
        return dict(reason="no hidden frame"), None

    def matrix(records):
        return np.array([[r[k] for k in FEATURES] for r in records])

    reference = matrix(hist)
    mu = reference.mean(0)
    sd = reference.std(0)
    active = sd > 1e-12
    if sum(active) < 2:
        return dict(reason="constant features"), None

    def scale(a):
        return (a - mu)[:, active] / sd[active]

    ref = scale(reference)
    _, s, vt = np.linalg.svd(ref, full_matrices=False)
    for v in vt:
        if v[np.argmax(abs(v))] < 0:
            v *= -1
    x = scale(matrix(valid))
    coords = x @ vt[:2].T
    for i, r in enumerate(valid):
        distances = np.linalg.norm(ref - x[i], axis=1)
        if i < len(hist):
            distances[i] = np.inf
        r.update(
            pc1=float(coords[i, 0]),
            pc2=float(coords[i, 1]),
            nearest_hidden=float(distances.min()),
            in_box=bool(((x[i] >= ref.min(0)) & (x[i] <= ref.max(0))).all()),
        )
    colors = dict(hidden="#949da5", A="#0070ad", B="#00744f", C="#a1427b")
    plot = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="540"><rect width="100%" height="100%" fill="white"/><text x="20" y="23">Exploratory PC1 × PC2 · grey hidden · blue A · green B · purple C · radius by log(1 + work)</text>'
    ]
    for subset, x0 in [("all", 0), ("qualified", 500)]:
        plot.append(f'<text x="{x0 + 20}" y="52">{subset}</text>')
        for r, (u, v) in zip(
            valid, (coords - coords.min(0)) / np.maximum(np.ptp(coords, axis=0), 1e-12)
        ):
            if subset == "qualified" and r["arm"] != "hidden" and not r["qualified"]:
                continue
            radius = 1.6 + math.log1p(r.get("work") or 0)
            plot.append(
                f'<circle cx="{x0 + 20 + 450 * u:.2f}" cy="{515 - 440 * v:.2f}" r="{radius:.2f}" opacity=".47" fill="{colors[r["arm"]]}"><title>Work {r.get("work")} · gap {r.get("gap")}</title></circle>'
            )
    return dict(
        features=FEATURES,
        excluded=len(rows) - len(valid),
        hidden_n=len(hist),
        constant=list(np.array(FEATURES)[~active]),
        means=mu.tolist(),
        sd=sd.tolist(),
        components=vt[:2].tolist(),
        explained=(s * s / (s @ s)).tolist(),
    ), "".join(plot + ["</svg>"])


def add_hidden(db):
    sets = defaultdict(lambda: defaultdict(list))
    rows = []
    if db.m["mode"] != "pilot":
        for g, group in db.frame.items():
            for i, a in enumerate(group):
                if i == db.a["assignment"][g]:
                    continue
                sets[g]["hidden"].append((a["demand"], True, g + str(i)))
                rows.append(
                    dict(g=g, arm="hidden", **factors(g), **features(a["demand"], a))
                )
    return sets, rows


def coverage(rows, projection, seed):
    """Match complete-feature records within each configuration, using the hidden scaling."""
    if "means" not in projection:
        return []
    sd = np.array(projection["sd"])
    mean = np.array(projection["means"])
    active = sd > 1e-12
    data = defaultdict(lambda: defaultdict(list))
    rng = random.Random(seed)
    for r in rows:
        key = data[r["g"]]
        if "pc1" in r:
            vector = (np.array([r[k] for k in FEATURES]) - mean)[active] / sd[active]
            key[r["arm"]].append((vector, r["arm"] == "hidden" or r["qualified"]))
    results = []
    for g, group in sorted(data.items()):
        for subset in ["all", "qualified"]:
            records = {
                a: [x for x, q in group[a] if q or subset == "all"]
                for a in ("hidden", "A", "B", "C")
            }
            m = min(4, *map(len, records.values()))
            for arm, x in records.items():
                n = len(x)
                spread = None
                matched = None
                if n > 1:
                    spread = float(np.ptp(x, axis=0).mean())
                    if m >= 2:
                        if m == n:
                            matched = spread
                        else:
                            selected = np.array(
                                [rng.sample(range(n), m) for _ in range(1000)]
                            )
                            matched = float(
                                np.ptp(np.array(x)[selected], axis=1).mean()
                            )
                results.append(
                    dict(
                        g=g,
                        arm=arm,
                        subset=subset,
                        complete=n,
                        matched_n=m,
                        mean_feature_range=spread,
                        matched_mean_feature_range=matched,
                    )
                )
    return results
