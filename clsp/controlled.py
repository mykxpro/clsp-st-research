"""Controlled v1. Pure design, scheduling and measurement of LLM originals."""

import random
import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from statistics import mean, pstdev

from clsp.instances import TARGET_RANGE, TARGET_UTILISATION, input_digest, production_workload

VERSION = "Controlled v1"
SIZES = ((3, 5), (6, 15), (6, 30))
BLOCKS = {"pilot": 3, "main": 20}
DEFAULT_SEED = 20261217
NOMINAL = Fraction(str(TARGET_UTILISATION))
LOW, HIGH = (Fraction(str(x)) for x in TARGET_RANGE)
if (LOW, NOMINAL, HIGH) != (Fraction(89, 100), Fraction(9, 10), Fraction(91, 100)):
    raise RuntimeError("The nominal target changed. Version the controlled design before use.")


@dataclass(frozen=True)
class Band:
    low: int
    high: int
    aim: int
    setup_per_product: int


BANDS = {
    "low": Band(95, 100, 98, 8),
    "medium": Band(105, 110, 108, 18),
    "high": Band(115, 125, 120, 30),
}


def validate_series(series, phase, seed):
    if not isinstance(series, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", series):
        raise ValueError(
            "Use a fresh series ID of 1–64 letters, digits, dots, underscores or hyphens."
        )
    if not isinstance(phase, str) or phase not in BLOCKS:
        raise ValueError("Choose pilot or main.")
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("Schedule seed must be an integer from 0 to 4294967295.")


@dataclass(frozen=True)
class Controlled:
    """A scheduled request. Only the pressure and size affect model text."""

    series: str
    pressure: str
    replicate: int = 1
    phase: str = "pilot"
    seed: int = DEFAULT_SEED

    def __post_init__(self):
        validate_series(self.series, self.phase, self.seed)
        if not isinstance(self.pressure, str) or self.pressure not in BANDS:
            raise ValueError("Choose low, medium or high pressure.")
        if type(self.replicate) is not int or not 1 <= self.replicate <= BLOCKS[self.phase]:
            raise ValueError(f"Replicate must be an integer from 1 to {BLOCKS[self.phase]}.")


def plan(series, phase="pilot", seed=DEFAULT_SEED):
    """Preview generation kwargs in balanced blocks. Never touch the global RNG or history."""
    validate_series(series, phase, seed)
    rng = random.Random(seed)
    requests = []
    for block in range(1, BLOCKS[phase] + 1):
        cells = list(product(SIZES, BANDS))
        rng.shuffle(cells)
        for (n, t), pressure in cells:
            requests.append(
                {
                    "products": n,
                    "periods": t,
                    "controlled": Controlled(series, pressure, block, phase, seed),
                }
            )
    return requests


def anchors(n, t, pressure):
    if type(n) is not int or type(t) is not int or (n, t) not in SIZES:
        raise ValueError("Controlled v1 supports 3×5, 6×15 and 6×30.")
    band = BANDS[pressure]
    return {
        "capacity": 100 * n * t,
        "workload": 90 * n * t,
        "setup_sum": band.setup_per_product * n,
        "processing_sum": 2 * n,
        "mean_demand": 45,
        "capacity_low": 70 * n,
        "capacity_high": 130 * n,
        "pressure_aim_pct": band.aim,
        "pressure_range_pct": [band.low, band.high],
    }


def controlled_brief(n, t, design):
    a = anchors(n, t, design.pressure)
    band = BANDS[design.pressure]
    return f"""Generate one single-machine CLSP-ST benchmark with {n} products and {t} periods. Return one JSON object only.

Each product has demand in every period. Initial inventory is zero. Demand is due by the end of the period. Inventory may be carried forward. Production and each setup use the same machine capacity. A product produced in a period incurs one setup for that period. Setups do not carry over.

Generate the data yourself. Use these design targets.
- Total capacity across all periods near {a["capacity"]}.
- Total production workload near {a["workload"]}.
- Nominal utilisation W / C near 90%, acceptable from 89% through 91%.
- Sum of the {n} item setup times near {a["setup_sum"]}.
- Lot-for-lot utilisation (W + {t} × S) / C near {band.aim}%, acceptable from {band.low}% through {band.high}%.

Here C is the sum of capacity values, W is the sum over products of each production time times that product's total demand, and S is the sum of item setup times. Nominal utilisation excludes setups. Lot-for-lot utilisation counts each item setup once per period because all demands are positive. It may exceed 100%.

Choose production times from 1, 2 and 3, using at least two distinct values and aiming for a sum of {a["processing_sum"]}. Use positive integer demands between 10 and 100. Aim for a mean near 45. Give each product a different, nonconstant demand pattern. Include peaks at different dates across products. Avoid repeated rows and a common scaled pattern.

Use different positive integer setup times across products, with at least two distinct values. Choose integer setup costs from 50 to 500 and integer holding costs from 1 to 10. Set every initial inventory entry to zero.

Choose a nonconstant positive integer capacity vector. Aim to keep each period between {a["capacity_low"]} and {a["capacity_high"]} time units. Allow at least enough capacity in period 1 for all first-period demand and all mandatory first-period setups. Do not match every period's capacity mechanically to that period's demand. Some periods may require earlier production.

Check dimensions and aggregate targets before responding. Do not return calculations, aggregate metrics, a production plan, a feasibility label, comments or Markdown."""


def positive_integers(values):
    return all(type(x) is int and x > 0 for x in values)


def target_test(instance, *, version):
    """Existence under v1's unrestricted positive-integer capacity repair policy only.

    The first period needs all setups. Each later period either uses at least one
    setup unit or wastes at least one unit of allocated capacity. Producing all
    demand immediately attains this bound. Additional capacity may be unused.
    """
    result = {
        "target_possible": "unknown",
        "method": "unsupported",
        "reason": None,
        "capacity_interval": None,
        "minimum_capacity": None,
        "maximum_nominal_ratio": None,
    }
    if version != VERSION:
        return dict(result, reason="Unverified repair policy or design version")
    if any(instance["initial_inventory"]):
        return dict(result, reason="Nonzero opening inventory")
    if not all(positive_integers(row) for row in instance["demand"]):
        return dict(result, reason="Requires positive integer demand in every period")
    w = sum(
        Fraction(str(p)) * sum(row)
        for p, row in zip(instance["production_time"], instance["demand"], strict=True)
    )
    if w.denominator != 1:
        return dict(result, reason="Requires positive integer production times")
    w = int(w)
    periods = instance["num_periods"]
    lo = max(periods, (w * HIGH.denominator + HIGH.numerator - 1) // HIGH.numerator)
    hi = w * LOW.denominator // LOW.numerator
    result.update(capacity_interval=[lo, hi])
    if not positive_integers(instance["setup_time"]) or not positive_integers(
        instance["production_time"]
    ):
        if lo > hi:
            return dict(
                result,
                method="integer interval",
                target_possible="no",
                reason="Empty admissible capacity interval",
            )
        return dict(result, reason="Requires positive integer processing and setup times")
    minimum = w + sum(instance["setup_time"]) + periods - 1
    possible = max(lo, minimum) <= hi
    reason = None
    if lo > hi:
        reason = "Empty admissible capacity interval"
    elif not possible:
        reason = "Minimum feasible capacity exceeds the target maximum"
    return dict(
        result,
        method="Controlled v1 exact minimum",
        minimum_capacity=minimum,
        maximum_nominal_ratio=w / minimum,
        target_possible="yes" if possible else "no",
        reason=reason,
    )


def measure(instance, *, products, periods, pressure):
    """Measure a validated controlled original without generating or modifying data."""
    a = anchors(products, periods, pressure)
    demand, cap = instance["demand"], instance["capacity"]
    p, setup = instance["production_time"], instance["setup_time"]
    n, t = instance["num_products"], instance["num_periods"]
    values = [d for row in demand for d in row]
    w, c, s = production_workload(instance), sum(cap), sum(setup)
    loads, lfl, margins = [], [], []
    # Exact comparisons even for off-profile decimal times accepted by the schema.
    proc = [Fraction(str(x)) for x in p]
    times = [Fraction(str(x)) for x in setup]
    started = set()
    balance = 0
    for available, column in zip(cap, zip(*demand, strict=True), strict=True):
        active = {i for i, d in enumerate(column) if d > 0}
        load = sum(x * d for x, d in zip(proc, column, strict=True))
        loads.append(load)
        lfl.append(load + sum(times[i] for i in active))
        balance += available - load - sum(times[i] for i in active - started)
        started.update(active)
        margins.append(balance)
    exact_workload = sum(loads)
    nominal = exact_workload / c
    pressure_ratio = sum(lfl) / c
    realised = next(
        (name for name, b in BANDS.items() if b.low <= 100 * pressure_ratio <= b.high), "outside"
    )
    nominal_hit = LOW <= nominal <= HIGH
    pressure_hit = realised == pressure
    peaks = [row.index(max(row)) + 1 for row in demand]
    distinct = len(set(map(tuple, demand)))
    patterns = {tuple(Fraction(d, sum(row) or 1) for d in row) for row in demand}
    domain = {
        "integer_demand_10_100": all(type(d) is int and 10 <= d <= 100 for d in values),
        "integer_processing_1_3": all(type(x) is int and 1 <= x <= 3 for x in p),
        "positive_integer_setup": positive_integers(setup),
        "integer_setup_cost_50_500": all(
            type(x) is int and 50 <= x <= 500 for x in instance["setup_cost"]
        ),
        "integer_holding_cost_1_10": all(
            type(x) is int and 1 <= x <= 10 for x in instance["holding_cost"]
        ),
        "positive_integer_capacity": positive_integers(cap),
        "zero_stock": not any(instance["initial_inventory"]),
    }
    checks = {
        **domain,
        "dimensions": (n, t) == (products, periods),
        "nominal_hit": nominal_hit,
        "pressure_hit": pressure_hit,
        "first_period_ok": margins[0] >= 0,
        "nonconstant_demand": all(len(set(row)) > 1 for row in demand),
        "distinct_rows": distinct == n,
        "distinct_patterns": len(patterns) == n,
        "different_peak_dates": len(set(peaks)) > 1,
        "heterogeneous_processing": len(set(p)) >= 2,
        "heterogeneous_setup": len(set(setup)) >= 2,
        "nonconstant_capacity": len(set(cap)) >= 2,
        "capacity_preference": all(a["capacity_low"] <= x <= a["capacity_high"] for x in cap),
        "capacity_not_proportional_to_load": any(
            x * c != y * exact_workload for x, y in zip(loads, cap)
        ),
    }
    physical = {k: v for k, v in instance.items() if k not in ("setup_cost", "holding_cost")}
    actual = {
        "workload": w,
        "capacity": c,
        "setup_sum": s,
        "processing_sum": sum(p),
        "mean_demand": mean(values),
    }
    return {
        "requested_size": [products, periods],
        "measured_size": [n, t],
        "requested_pressure": pressure,
        "realised_pressure": realised,
        **actual,
        "anchors": a,
        "anchor_deviations": {k: v - a[k] for k, v in actual.items()},
        "nominal_ratio": float(nominal),
        "lot_for_lot_ratio": float(pressure_ratio),
        "nominal_hit": nominal_hit,
        "pressure_hit": pressure_hit,
        "joint_hit": nominal_hit and pressure_hit,
        "integer_domain": all(domain.values()),
        "in_profile": all(domain.values())
        and checks["dimensions"]
        and nominal_hit
        and pressure_hit
        and margins[0] >= 0,
        "period_workload": list(map(float, loads)),
        "lot_for_lot_load": list(map(float, lfl)),
        "prefix_margins": list(map(float, margins)),
        "first_margin": float(margins[0]),
        "minimum_margin": float(min(margins)),
        "first_negative_period": next((k for k, m in enumerate(margins, 1) if m < 0), None),
        "overloaded_periods": sum(x > y for x, y in zip(lfl, cap)),
        "demand_cv": pstdev(values) / mean(values),
        "capacity_cv": pstdev(cap) / mean(cap),
        "duplicate_rows": n - distinct,
        "peak_periods": peaks,
        "distinct_peak_dates": len(set(peaks)),
        "distinct_production_times": len(set(p)),
        "distinct_setup_times": len(set(setup)),
        "maximum_capacity_share": max(cap) / c,
        "checks": checks,
        "misses": [key for key, ok in checks.items() if not ok],
        "input_sha256": input_digest(instance),
        "physical_sha256": input_digest(physical),
        **target_test(instance, version=VERSION),
    }
