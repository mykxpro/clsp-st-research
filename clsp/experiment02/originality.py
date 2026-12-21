"""Exact integer primal-dual assignment. No floating-point ranking or chronology changes."""

from fractions import Fraction as F
from itertools import chain
from math import gcd, lcm

from .design import KEYS, check, instance, numeric, sha


def integer_rows(d):
    if all(type(x) is int for row in d for x in row):
        return d, 1
    v = [[F(x) for x in r] for r in d]
    scale = lcm(*(x.denominator for x in chain.from_iterable(v)))
    return [[int(x * scale) for x in row] for row in v], scale


def assign(cost):
    """Shortest augmenting paths for square assignment, with arbitrary-size integer potentials."""
    n = len(cost)
    u = [0] * (n + 1)
    v = u.copy()
    match = u.copy()
    prev = u.copy()
    for i in range(1, n + 1):
        match[0] = i
        j = 0
        left = set(range(1, n + 1))
        used = [0]
        slack = [None] * (n + 1)
        while True:
            row = match[j]
            best = None
            nxt = None
            for k in left:
                c = cost[row - 1][k - 1] - u[row] - v[k]
                if slack[k] is None or c < slack[k]:
                    slack[k] = c
                    prev[k] = j
                if best is None or (slack[k], k) < (best, nxt):
                    best, nxt = slack[k], k
            for k in used:
                u[match[k]] += best
                v[k] -= best
            for k in left:
                slack[k] -= best
            j = nxt
            if not match[j]:
                break
            used.append(j)
            left.remove(j)
        while j:
            match[j] = match[prev[j]]
            j = prev[j]
    perm = [0] * n
    for j in range(1, n + 1):
        perm[match[j] - 1] = j - 1
    # More than one assignment iff the tight-edge graph admits an alternating cycle.
    graph = [
        [k for k, j in enumerate(perm) if k != i and cost[i][j] == u[i + 1] + v[j + 1]]
        for i in range(n)
    ]
    seen = set()
    stack = set()

    def cycle(i):
        if i in seen:
            return i in stack
        seen.add(i)
        stack.add(i)
        if any(cycle(k) for k in graph[i]):
            return True
        stack.remove(i)
        return False

    return -v[0], perm, any(cycle(i) for i in range(n))


def distance(a, b, normal=False):
    a, p = integer_rows(a)
    b, q = integer_rows(b)
    if normal:
        p = sum(map(sum, a)) or 1
        q = sum(map(sum, b)) or 1
    scale = lcm(p, q)

    def scaled(z, w):
        return [[v * (scale // w) for v in r] for r in z] if w != scale else z

    a, b = scaled(a, p), scaled(b, q)
    check(
        len(a) == len(b) and all(len(r) == len(a[0]) for r in a + b),
        "Incompatible demand",
    )
    cost = [[sum(abs(x - y) for x, y in zip(r, s)) for s in b] for r in a]
    num, match, tied = assign(cost)
    den = sum(map(sum, a)) + sum(map(sum, b))
    return dict(
        numerator=num,
        denominator=den,
        scale=scale,
        assignment=match,
        assignment_tied=tied,
        d=str(F(num, den) if den else F(0)),
    )


def credits(values):
    z = list(map(F, values))
    m = min(z)
    k = z.count(m)
    s = [F(int(x == m), k) for x in z]
    e = [(sum(z) - x) / (len(z) - 1) - x for x in z]
    check(sum(s) == 1 and sum(e) == 0, "Invalid scores")
    return dict(
        credits=[int(x * 60) for x in s],
        excess=list(map(str, e)),
        ties=k,
        margin=str(sorted(z)[1] - m),
    )


def score(d, candidates, label):
    check(len(candidates) == 5, "Expected five historical candidates")
    matches = [distance(d, a["demand"]) for a in candidates]
    z = credits([r["d"] for r in matches])
    return dict(
        **z, matches=matches, S=z["credits"][label] / 60, E=float(F(z["excess"][label]))
    )


def fingerprints(a, d):
    result = {}
    if d is not None:
        z, _ = integer_rows(d)
        factor = gcd(*chain.from_iterable(z)) or 1

        def reduced(row, k):
            return [x // k for x in row]

        result.update(
            ordered_demand=sha(numeric(d)),
            permuted_demand=sha(numeric(sorted(d))),
            global_scale=sha(numeric(sorted(reduced(r, factor) for r in z))),
            row_scale=sha(numeric(sorted(reduced(r, gcd(*r) or 1) for r in z))),
        )
    if a:
        rows = list(
            zip(
                *(
                    a[k]
                    for k in (
                        "demand",
                        "production_time",
                        "setup_time",
                        "initial_inventory",
                        "setup_cost",
                        "holding_cost",
                    )
                )
            )
        )

        def key(n):
            return sha(
                numeric(
                    [
                        a[KEYS[0]],
                        a[KEYS[1]],
                        a["capacity"],
                        sorted([list(r[:n]) for r in rows]),
                    ]
                )
            )

        result.update(physical=key(4), full=key(6), ordered_full=sha(instance(a)))
    return result


def index(cases):
    from collections import defaultdict

    buckets = defaultdict(set)
    for a in cases:
        for k, h in fingerprints(a, a["demand"]).items():
            buckets[k].add(h)
    return buckets
