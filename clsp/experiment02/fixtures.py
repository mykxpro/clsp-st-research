"""Bounded engineering fixtures. No historical values are used to construct demand."""

import random

from .design import (
    COSTS,
    GRID,
    HOLD,
    KEYS,
    PILOT,
    TIMES,
    check,
    factors,
    instance,
    seeds,
    sha,
)
from .originality import fingerprints, index
from .parse import assess
from .solver import verify

FIXTURE_SEED = seeds("pilot-engineering-03")["fixtures"]


def shadow(g, rng):
    f = factors(g)
    n = f["n"]
    c = f["capacity"]

    def mixed(levels):
        v = levels * (n // 5)
        rng.shuffle(v)
        return v

    times = mixed(TIMES[f["s"]])
    if g.startswith("M") and c - sum(times) < 80 * n:
        times = [TIMES[f["s"]][0]] * n
    cols = []
    draws = []
    low = f["variability"] == "low"
    for j in range(20):
        for k in range(1, 1001):
            # For tight cases, widen the lower tail by reducing the upper endpoint.
            lo, hi = (75, 124) if low else (0, 199)
            if k > 20:
                hi = min(hi, 2 * ((c - sum(times)) // n) - lo)
            col = [rng.randint(lo, hi) for _ in range(n)]
            if j < 4:
                for i in rng.sample(range(n), n // 2):
                    col[i] = 0
            if sum(col) + sum(s for s, x in zip(times, col) if x) <= c:
                break
        else:
            raise ValueError("fixture construction exhausted")
        draws.append(k)
        cols.append(col)
    d = list(map(list, zip(*cols)))
    a = dict(
        zip(
            KEYS,
            [
                n,
                20,
                d,
                [c] * 20,
                [1] * n,
                times,
                mixed(COSTS[f["tbo"]]),
                mixed(HOLD),
                [0] * n,
            ],
        )
    )
    plan = dict(
        production=d,
        inventory=[[0] * 20 for _ in d],
        setup=[[int(x > 0) for x in r] for r in d],
    )
    obj = sum(b * sum(r) for b, r in zip(a["setup_cost"], plan["setup"]))
    return a, dict(
        sha256=sha(instance(a)),
        draws=draws,
        mean_late=sum(map(sum, cols[4:])) / (16 * n),
        early_zero=sum(r.count(0) for r in cols[:4]) / (4 * n),
        plan=plan,
        objective=obj,
        verification=verify(a, plan, obj),
    )


def engineering(g, rng):
    # Stagger two-period lots. The first due date for the odd cohort is period 2.
    # This avoids depressing demand by forcing a setup on every positive cell.
    f = factors(g)
    n = f["n"]
    cap = f["capacity"]

    def draw(levels):
        return rng.sample(levels * (n // 5), n)

    times = draw(TIMES[f["s"]])
    cost = draw(COSTS[f["tbo"]])
    h = draw(HOLD)
    phase = rng.sample([0, 1] * (n // 2), n)
    zero = [{i for i in range(n) if phase[i]}] + [
        set(rng.sample(range(n), n // 2)) for j in range(3)
    ]
    d = [[0] * 20 for _ in phase]
    x = [[0] * 20 for _ in phase]
    draws = []
    lo, hi = (75, 124) if f["variability"] == "low" else (0, 199)
    for t in range(20):
        products = [i for i in range(n) if phase[i] == t % 2]
        cells = [
            (i, j)
            for i in products
            for j in range(t, min(t + 2, 20))
            if j >= 4 or i not in zero[j]
        ]
        for k in range(1, 1001):
            values = [rng.randint(lo, hi) for _ in cells]
            if sum(values) + sum(times[i] for i in products) <= cap:
                break
        else:
            raise ValueError("engineering fixture exhausted")
        draws.append(k)
        for (i, j), v in zip(cells, values):
            d[i][j] = v
            x[i][t] += v
    a = dict(zip(KEYS, [n, 20, d, [cap] * 20, [1] * n, times, cost, h, [0] * n]))
    stock = [
        [sum(u[: t + 1]) - sum(v[: t + 1]) for t in range(20)] for u, v in zip(x, d)
    ]
    plan = dict(
        production=x, inventory=stock, setup=[[int(v > 0) for v in r] for r in x]
    )
    obj = sum(b * sum(r) for b, r in zip(cost, plan["setup"])) + sum(
        float(b) * sum(r) for b, r in zip(h, stock)
    )
    return a, dict(
        sha256=sha(instance(a)),
        draws=draws,
        mean_late=sum(sum(r[4:]) for r in d) / (16 * n),
        early_zero=sum(r[:4].count(0) for r in d) / (4 * n),
        plan=plan,
        objective=obj,
        verification=verify(a, plan, obj),
    )


def fixtures(history):
    rng = random.Random(FIXTURE_SEED)
    seen = index(a for group in history.values() for a in group)
    output = {}
    proof = {}
    for g in PILOT:
        a, p = engineering(g, rng)
        flags, _, _ = assess(g, instance(a))
        check(
            flags["structure_ok"] and flags["spec_ok"] and flags["model_ready"],
            "fixture domain",
        )
        for k, h in fingerprints(a, a["demand"]).items():
            if k in ("physical", "permuted_demand", "global_scale"):
                check(h not in seen[k], "fixture collision")
                seen[k].add(h)
        output[g] = [a]
        proof[g] = {**p, "instance": instance(a)}
    return output, proof


def synthetic():
    # Deliberately separate namespace. These are not pilot or formal assignments.
    rng = random.Random(3017)
    return {"M" + g[1:]: [shadow("M" + g[1:], rng)[0] for _ in range(5)] for g in GRID}
