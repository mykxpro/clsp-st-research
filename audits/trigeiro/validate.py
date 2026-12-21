"""Two-stage Gurobi feasibility audit. No application entry points or history writes."""

import inspect
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import gurobipy as gp
from gurobipy import GRB
from source import OUT, case, compact, dump, json, require, sha, table

from clsp.solver import build_model

# One per product count × target. Rotate all remaining factors including suffix.
PANEL = [
    f"X{i + 1}{1 + (i + j) % 2}{(1, 2, 4)[(i + j) % 3]}{1 + j % 2}{7 + j}{'abcde'[(3 * i + j) % 5]}"
    for i in range(3)
    for j in range(3)
]
PARAMS = {
    "OutputFlag": 0,
    "Threads": 1,
    "Seed": 17,
    "TimeLimit": 6,
    "WorkLimit": 1.5,
    "MIPFocus": 1,
    "DualReductions": 0,
    "MIPGap": 0,
    "MIPGapAbs": 0,
    "IntFeasTol": 1e-8,
    "FeasibilityTol": 1e-8,
}
VERSION = {
    "parameters": PARAMS,
    "gurobi": list(gp.gurobi.version()),
    "model_sha256": sha(inspect.getsource(build_model).encode()),
}
EXTENDED = dict(PARAMS, WorkLimit=12, TimeLimit=35, Heuristics=0.65)
TOL = 1e-5


def verify(a, plan, cost):
    """Check balance via cumulative production. Use original, unrounded quantities."""
    n, t = a["num_products"], a["num_periods"]
    prod = [0.0] * t
    setup = [0.0] * t
    obj = 0
    count = 0
    for i in range(n):
        stock = a["initial_inventory"][i]
        p = a["production_time"][i]
        s = a["setup_time"][i]
        for j, c in enumerate(a["capacity"]):
            x, h, b = (plan[k][i][j] for k in ("production", "inventory", "setup"))
            y = round(b)
            stock += x - a["demand"][i][j]
            require(
                all(map(math.isfinite, (x, h, b)))
                and min(x, h, stock) >= -TOL
                and abs(stock - h) <= TOL,
                "stock",
            )
            require(
                y in (0, 1)
                and abs(y - b) <= TOL
                and x <= max(0, (c - s) / p) * y + TOL,
                "setup",
            )
            prod[j] += x * p
            setup[j] += y * s
            count += y
            obj += a["holding_cost"][i] * h + a["setup_cost"][i] * y
    require(
        all(x + y <= c + TOL for x, y, c in zip(prod, setup, a["capacity"])), "capacity"
    )
    require(math.isclose(obj, cost, abs_tol=1e-4, rel_tol=1e-8), "cost")
    total = sum(a["capacity"])
    return {
        "plan_verified": True,
        "setup_count": count,
        "production_usage": sum(prod),
        "setup_usage": sum(setup),
        "remaining_capacity": total - sum(prod) - sum(setup),
        "actual_pct": 100 * (sum(prod) + sum(setup)) / total,
        "end_inventory": sum(row[-1] for row in plan["inventory"]),
    }


def status(code, count):
    if count:
        return "optimal" if code == GRB.OPTIMAL else "feasible_unproven"
    return "infeasible" if code == GRB.INFEASIBLE else "unresolved"


def finite(z):
    return z if math.isfinite(z) and abs(z) < GRB.INFINITY else None


def solve(job):
    x, folder, stage = job
    a, lt, ot = case(folder)
    path = OUT / stage / (x + ".json")
    parameters = EXTENDED if stage == "extended" else PARAMS
    key = sha(
        compact([{**VERSION, "parameters": parameters}, a, lt, ot, x, folder]).encode()
    )
    if path.exists():
        r = json.loads(path.read_bytes())
        require(r["key"] == key, "Stale checkpoint. Use a fresh TTM_OUTPUT.")
        if r["plan"]:
            metrics = verify(a, r["plan"], r["incumbent"])
            require(metrics == {k: r[k] for k in metrics}, "checkpoint")
        return {k: v for k, v in r.items() if k != "plan"}
    model, *vars_ = build_model(a)
    with model as m:
        for k, v in parameters.items():
            m.setParam(k, v)
        m.optimize()
        r = {
            "ttm": x,
            "folder": folder,
            "configuration": x[:-1],
            "n": a["num_products"],
            "key": key,
            "status": status(m.Status, m.SolCount),
            "solver_status": m.Status,
            "incumbent": None,
            "bound": finite(m.ObjBound),
            "gap": None,
            "runtime_s": m.Runtime,
            "work": m.Work,
            "nodes": m.NodeCount,
            "total_capacity": sum(a["capacity"]),
            "plan_verified": False,
            "plan": None,
        }
        if m.SolCount:
            r.update(incumbent=m.ObjVal, gap=finite(m.MIPGap))
            r["plan"] = {
                k: [[v[i, j].X for j in range(20)] for i in range(a["num_products"])]
                for k, v in zip(("production", "inventory", "setup"), vars_)
            }
            try:
                r.update(verify(a, r["plan"], r["incumbent"]))
            except ValueError as exc:
                r.update(status="invalid", error=str(exc))
        dump(path, r)
        del r["plan"]
        return r


def run(stage):
    require(stage in ["panel", "plans", "extended"], stage)
    mp = json.loads((OUT / "x_index.json").read_bytes())
    if stage == "plans":
        require((OUT / "panel.csv").exists(), "Run panel first")
    (OUT / stage).mkdir(exist_ok=True)
    jobs = [(x, mp[x], stage) for x in (PANEL if stage == "panel" else sorted(mp))]
    if stage == "extended":
        require(
            (OUT / "first_pass.csv").exists(),
            "Finish the first pass before the extension",
        )
        jobs = [
            job
            for job in jobs
            if json.loads((OUT / "plans" / (job[0] + ".json")).read_bytes())["status"]
            == "unresolved"
        ]
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(solve, jobs))
    print(stage, round(time.monotonic() - start, 2), "wall seconds")
    if rows:
        table("first_pass" if stage == "plans" else stage, rows)
    dump(
        OUT / "settings.json",
        dict(**VERSION, extended=EXTENDED, panel=PANEL, workers=3, tolerance=TOL),
    )


if __name__ == "__main__":
    run(sys.argv[1])
