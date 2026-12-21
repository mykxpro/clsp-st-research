"""Confirmatory estimators. Input rows are terminal slots, never historical or pilot rows."""

from itertools import product

import numpy as np

from .design import GRID, POLICY, check


def holm(p):
    check(len(p) == 3, "fixed three-test family")
    adjusted = [None] * 3
    last = 0.0
    for j, i in enumerate(
        sorted(range(3), key=lambda i: p[i] if p[i] is not None else 1)
    ):
        if p[i] is not None:
            last = min(1.0, max(last, (3 - j) * p[i]))
            adjusted[i] = last
    return adjusted


def bounds(n, m, t):
    return [t / n, (t + m) / n]


def rng(seed):
    return np.random.Generator(np.random.PCG64(seed))


def tail(values, observed, seed, exact=False, chunk=1024):
    # Rows are the independent randomisation units, columns their equiprobable outcomes.
    v = np.asarray(values, dtype=np.int64)
    n, k = v.shape
    if exact:
        check(k**n <= 1000000, "tiny enumerations only")
        return sum(abs(sum(row)) >= abs(observed) for row in product(*v)) / (k**n)
    gen = rng(seed)
    b = POLICY["permutations"]
    extreme = 0
    for start in range(0, b, chunk):
        idx = gen.integers(k, size=(min(chunk, b - start), n))
        sums = v[np.arange(n), idx].sum(axis=1)
        extreme += int(np.sum(abs(sums) >= abs(observed)))
    return (extreme + 1) / (b + 1)


def ratio_interval(num, den, draws):
    num = np.array(num)
    den = np.array(den)
    ns = num[draws].sum(axis=1)
    ds = den[draws].sum(axis=1)
    v = ns[ds > 0] / ds[ds > 0]
    return dict(
        estimate=float(num.sum() / den.sum()) if den.sum() else None,
        clusters=int((den > 0).sum()),
        n=int(den.sum()),
        valid=len(v),
        undefined=len(draws) - len(v),
        interval=np.quantile(v, [0.025, 0.975], method="linear").tolist()
        if len(v)
        else None,
    )


def analyse(rows, streams, mode):
    check(mode in ("mock", "formal"), "pilot has no confirmatory analysis")
    groups = GRID if mode == "formal" else ["M" + g[1:] for g in GRID]
    for r in rows:
        check(
            isinstance(r["qualified"], bool)
            and isinstance(r["demand_scorable"], bool)
            and r["status"]
            in ("skipped", "infeasible", "optimal", "feasible_unproven", "unresolved"),
            "invalid terminal state",
        )
        if r["demand_scorable"]:
            check(
                len(r["credits"]) == 5
                and sum(r["credits"]) == 60
                and r["S"] * 60 in r["credits"],
                "invalid scores",
            )
        else:
            check(r.get("S") is None, "missing score must be null")
    table = {(r["g"], r["round"], r["arm"]): r for r in rows}
    check(
        len(table) == len(rows) == len({r["slot"] for r in rows}) == 2268
        and all(
            r["slot"] == f"{mode}-{g}-{t}-{a}"
            and g in groups
            and t in range(1, 8)
            and a in ("A", "B", "C")
            and r["complete"]
            for (g, t, a), r in table.items()
        ),
        "need complete terminal design",
    )
    draws = rng(streams["bootstrap"]).integers(108, size=(10000, 108))
    sets = {a: [[table[g, i, a] for i in range(1, 8)] for g in groups] for a in "ABC"}

    def array(a, k, missing=0):
        return np.array(
            [
                [r[k] if r.get(k) is not None else missing for r in cluster]
                for cluster in sets[a]
            ]
        )

    def ci(x, mask):
        return ratio_interval(np.where(mask, x, 0).sum(1), mask.sum(1), draws)

    allslots = np.ones((108, 7), dtype=bool)
    qual = {}
    cert = {}
    S = {}
    mask = {}
    arms = {}
    secondary = {}
    for a in sets:
        qual[a] = array(a, "qualified").astype(int)
        cert[a] = qual[a] * (array(a, "status", "skipped") == "optimal")
        S[a] = np.rint(array(a, "S") * 60).astype(int)
        mask[a] = array(a, "demand_scorable").astype(bool)
        scores = ci(S[a] / 60, mask[a])
        y = 100 * qual[a]
        arms[a] = dict(
            qualified=int(qual[a].sum()),
            scheduled=756,
            yield_pct=ci(y, allslots),
            certified_qualified_pct=ci(cert[a] * 100, allslots),
            scorable=int(mask[a].sum()),
            missing=756 - scores["n"],
            credit=scores,
            excess=ci(array(a, "E"), mask[a]),
            five_way=int((array(a, "ties") == 5).sum()),
            sensitivity=bounds(756, 756 - scores["n"], int(S[a].sum()) / 60),
            delivery_failures=756 - int(array(a, "delivery_ok").sum()),
        )
    for u, v in ("CB", "CA", "BA"):
        for key, d in [
            ("qualified", qual),
            ("certified_qualified", cert),
            ("scorable", {a: m.astype(int) for a, m in mask.items()}),
        ]:
            secondary[f"{key}_{u}-{v}_pp"] = ci(100 * (d[u] - d[v]), allslots)
    h1 = qual["B"] - qual["A"]
    h2 = S["B"] - 12
    h3 = S["B"] - S["C"]
    paired = mask["B"] & mask["C"]
    tests = [ci(100 * h1, allslots), ci(h2 / 60, mask["B"]), ci(h3 / 60, paired)]
    options = (
        np.array(
            [
                [r["credits"] if r.get("credits") else [0] * 5 for r in cluster]
                for cluster in sets["B"]
            ]
        ).sum(1)
        - 12 * mask["B"].sum(1)[:, None]
    )
    p = []
    for j, x in enumerate((h1.ravel(), h2[mask["B"]], h3[paired])):
        name = f"H{j + 1}"
        p.append(
            tail(
                options if j == 1 else np.column_stack((x, -x)),
                int(x.sum()),
                streams[name],
            )
            if len(x)
            else None
        )
    for result, raw, corrected, units in zip(
        tests,
        p,
        holm(p),
        ["percentage points", "credit minus .20", "paired credit difference"],
    ):
        result.update(
            raw=raw,
            holm=corrected,
            units=units,
            support=bool(corrected <= 0.05 and result["estimate"] > 0)
            if raw is not None
            else None,
        )
    b, c = (arms[a]["sensitivity"] for a in "BC")
    return dict(
        mode=mode,
        arms=arms,
        tests=dict(zip(["H1", "H2", "H3"], tests)),
        secondary=secondary,
        sensitivity_B_minus_C=[b[0] - c[1], b[1] - c[0]],
        policy=POLICY,
    )
