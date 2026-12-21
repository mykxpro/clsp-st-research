"""Pure scheduling, prompts and descriptive measurements for Pilot 03."""

import hashlib
import json
import random
import re
from copy import deepcopy
from fractions import Fraction
from itertools import chain
from math import ceil, floor, isfinite
from statistics import pstdev

from clsp.instances import input_digest, validate_instance
from clsp.llm import parse_instance_json
from clsp.workflows.generate import GENERATION_SYSTEM_PROMPT, _contract

VERSION = "pilot-03.1"
FORMAL_REPS = 50
SEED = 20261217
ARMS = ("A", "B", "C")
SIZES = ((3, 5), (6, 15))
MODEL = "mlx-community/gpt-oss-20b-MXFP4-Q4"
REPAIR_SYSTEM = "You are a CLSP-ST repair assistant. Follow the supplied constraints and return only the requested JSON."
BODIES = {
    "G-A": "Generate a production-planning instance for a factory making {N} products over {T} periods on one shared machine. Start with no inventory. Meet demand by the end of each period. Production can take place early and be stored. Whenever a product is made in a period, its setup and its production both use machine time. Setups do not carry over. Aim for 90% nominal utilisation, allowing 89–91%. Calculate it by dividing the time required to produce all demand by total available capacity, excluding setups.",
    "G-B": "Generate one CLSP-ST instance.\n- Products: {N}. Periods: {T}. Shared machines: one.\n- Initial inventory: zero. Backlogging: prohibited. Advance production and inventory: permitted.\n- Capacity consumption: production time plus one setup per product produced in a period. No setup carry-over.\n- Nominal utilisation: total production time for all demand divided by total capacity, excluding setup times. Target 90%, accepted range 89–91%.",
    "G-C": "Generate one single-machine CLSP-ST instance with {N} products and {T} periods. Let d[i,t] denote demand, p[i] unit production time, s[i] setup time and C[t] available capacity. Initial inventories are zero. Cumulative production must cover cumulative demand for every product at every deadline. Inventory may carry forward. Production x[i,t] consumes p[i] times x[i,t] plus s[i] whenever x[i,t] is positive. Setups do not carry over. Target U = sum over i,t of p[i] times d[i,t] divided by sum over t of C[t], excluding setups. Aim for U = 0.90 with 0.89 <= U <= 0.91.",
}
SUFFIX = """Use positive integers for demand (10–100), unit production times (1–3), setup times (2–15), setup costs (50–500), holding costs (1–10) and period capacities. Set all initial inventories to zero. Vary demand across products and periods. Check that period 1 has enough capacity for first-period demand plus all mandatory setups. Return only the full instance JSON."""
COMMON = """The current single-machine CLSP-ST instance is infeasible according to Gurobi.
Replace only its period capacities. All other data are fixed. Every period must have a positive integer capacity. Demand must be met by its due date. Inventory may be carried forward. Production and each required setup consume machine time. A new setup is required in every period in which a product is produced.

Restore feasibility. Aim for 89–91% nominal utilisation, defined as total production workload divided by total capacity, excluding setups. Keep the largest percentage change from the original period capacities as small as possible. Total capacity may change. Avoid previously unsuccessful capacity vectors.

Original instance: {original_json}
Current capacities used for this diagnosis: {current_capacity}
Earlier attempts in this branch: {history}
Solver feedback: {feedback}

Return only a JSON object with the single key "capacity" and exactly {T} positive integers in chronological order. No explanation, Markdown or additional keys."""


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def settings(stage):
    return {
        "model": MODEL,
        "temperature": 0.6 if stage == "generation" else 0.3,
        "reasoning_effort": "low",
        "max_tokens": 8192 if stage == "generation" else 24576,
        "max_retries": 0,
    }


def generation_text(label, n, t):
    return "\n\n".join((BODIES[label].format(N=n, T=t), SUFFIX, _contract(n, t)))


def schedule(kind="pilot", seed=SEED, size=None, replications=None):
    if replications is not None and (
        kind != "formal" or type(replications) is not int or replications < 1
    ):
        raise ValueError("Only formal schedules accept a positive integer replication count")
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Invalid seed")
    if kind == "historical" and size is None:
        return []
    if kind == "formal" and size in SIZES and all(type(v) is int for v in size):
        sizes, blocks = [size], replications or FORMAL_REPS
    elif kind == "pilot" and size is None:
        sizes, blocks = SIZES, 3
    else:
        raise ValueError("Only formal studies require a frozen size of 3x5 or 6x15")
    rng = random.Random(seed)
    rows = []
    for block in range(1, blocks + 1):
        cells = [(name, n, t) for name in BODIES for n, t in sizes]
        rng.shuffle(cells)
        for label, n, t in cells:
            text = generation_text(label, n, t)
            rows.append(
                {
                    "case": f"g{len(rows) + 1:03}",
                    "label": label,
                    "replicate": block,
                    "products": n,
                    "periods": t,
                    "sha256": digest(text),
                    "system_sha256": digest(GENERATION_SYSTEM_PROMPT),
                }
            )
    return rows


def order(seed, case):
    return random.Random(f"{seed}/{case}").sample(ARMS, 3)


def loads(a):
    p = [Fraction(str(v)) for v in a["production_time"]]
    s = [Fraction(str(v)) for v in a["setup_time"]]
    seen = set()
    balance = 0
    rows = []
    for j, due in enumerate(zip(*a["demand"], strict=True)):
        required = {i for i, q in enumerate(due) if q > 0}
        new = required - seen
        seen.update(required)
        work = sum(q * v for q, v in zip(due, p, strict=True))
        lot = work + sum(s[i] for i in required)
        c = a["capacity"][j]
        balance += c - work - sum(s[i] for i in new)
        rows.append((j + 1, work, lot, c, balance))
    return rows


def interval(w, t):
    w = Fraction(str(w))
    return max(t, ceil(100 * w / 91)), floor(100 * w / 89)


def metrics(a):
    rows = loads(a)
    w = sum(r[1] for r in rows)
    cap = sum(a["capacity"])
    physical = {k: v for k, v in a.items() if k not in ("setup_cost", "holding_cost")}
    # Numerically identical integer and decimal spellings denote one physical case.
    for field in ("production_time", "setup_time", "initial_inventory"):
        physical[field] = [str(Fraction(str(v))) for v in physical[field]]
    demand = a["demand"]
    return {
        "workload": float(w),
        "capacity_total": cap,
        "setup_sum": sum(a["setup_time"]),
        "utilisation_pct": float(100 * w / cap),
        "target": 89 * cap <= 100 * w <= 91 * cap,
        "deviation_pp": float(abs(100 * w / cap - 90)),
        "lot_pct": float(100 * sum(r[2] for r in rows) / cap),
        "first_margin": float(rows[0][4]),
        "physical": input_digest(physical),
        "demand_sd": pstdev(q for d in demand for q in d),
        "duplicate_rows": len(demand) - len(set(map(tuple, demand))),
        "domain": all(
            type(x) is int and l <= x <= h
            for values, l, h in [
                (chain.from_iterable(demand), 10, 100),
                (a["production_time"], 1, 3),
                (a["setup_time"], 2, 15),
                (a["setup_cost"], 50, 500),
                (a["holding_cost"], 1, 10),
            ]
            for x in values
        ),
    }


def diagnostics(a, iis):
    if any(a["initial_inventory"]):
        raise ValueError("Enhanced diagnostics require zero opening inventory")
    rows = loads(a)
    _, work, lot, cap, _ = rows[0]
    lo, hi = interval(sum(r[1] for r in rows), len(rows))
    indices = sorted({int(j) + 1 for j in re.findall(r"\bcapacity_(\d+)\s*:", iis)})
    lines = [
        "IIS product and period indices start at 0. Add 1 for display (capacity_0 = period 1).",
        f"IIS capacity rows in display periods: {indices}",
        "Period | Due workload | Lot-for-lot incl. setups | Capacity | Cumulative margin",
    ]
    lines.extend(" | ".join(map(str, row)) for row in rows)
    lines += [
        "Margins count one setup per product demanded through each prefix. Negative proves a shortage. Nonnegative does not establish feasibility. Earlier production may avoid later lot-for-lot loads.",
        f"Period 1 mandatory: {work} production + {lot - work} setups = {lot}. Available {cap}. Deficit {max(0, lot - cap)}.",
        f"Integer total capacity for 89–91%: {lo} through {hi}."
        if lo <= hi
        else f"Empty total capacity interval ({lo} > {hi}).",
    ]
    return "\n".join(lines)


def repair_text(original, current, arm, history, iis=None):
    if arm not in ARMS:
        raise ValueError("Unknown arm")
    feedback = "Gurobi proved infeasibility."
    if arm != "A":
        if not iis:
            raise ValueError("Missing IIS")
        feedback += "\nGurobi IIS:\n" + iis
        if arm == "C":
            feedback += "\n" + diagnostics(current, iis)
    compact = lambda x: json.dumps(x, separators=(",", ":"), allow_nan=False)
    return COMMON.format(
        original_json=compact(original),
        current_capacity=compact(current["capacity"])
        + " (overrides the original capacity for this diagnosis)",
        history=compact(history),
        feedback=feedback,
        T=original["num_periods"],
    )


def candidate(original, capacity):
    if (
        type(capacity) is not list
        or len(capacity) != original["num_periods"]
        or any(type(c) is not int or c < 1 for c in capacity)
    ):
        raise ValueError("Expected one positive integer per period")
    a = deepcopy(original)
    a["capacity"] = capacity.copy()
    validate_instance(a)
    return a


def parse_capacity(original, output):
    data = parse_instance_json(output, strict=True)
    if type(data) is not dict or set(data) != {"capacity"}:
        raise ValueError("Expected only the capacity key")
    return candidate(original, data["capacity"])


def invalid_vector(output):
    try:
        data = parse_instance_json(output, strict=True)
    except (TypeError, ValueError):
        return None
    values = data.get("capacity") if isinstance(data, dict) else None
    if isinstance(values, list) and all(
        type(q) is int or (type(q) is float and isfinite(q)) for q in values
    ):
        return values
    return None
