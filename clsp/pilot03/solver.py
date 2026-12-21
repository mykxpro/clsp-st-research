"""Fixed model audit and independent minimum-distortion oracle. No legacy writes."""

import inspect
import math
import time
from pathlib import Path
from uuid import uuid4

import gurobipy as gp
from gurobipy import GRB

from clsp.instances import input_digest
from clsp.solver import build_model

from .design import candidate, digest, interval, loads

MODEL_VERSION = digest(inspect.getsource(build_model))
TOL = 1e-5
SETTINGS = {
    "OutputFlag": 0,
    "TimeLimit": 60,
    "MIPGap": 0.0,
    "MIPGapAbs": 1e-9,
    "DualReductions": 0,
    "Threads": 1,
}


def configure(m):
    for k, v in SETTINGS.items():
        m.setParam(k, v)


def audit(a, plan):
    x, h, y = (plan[k] for k in ("production", "inventory", "setup"))
    cost = 0
    for t, c in enumerate(a["capacity"]):
        load = 0
        for i, d in enumerate(a["demand"]):
            q, stock, b = x[i][t], h[i][t], y[i][t]
            previous = h[i][t - 1] if t else a["initial_inventory"][i]
            p, s = a["production_time"][i], a["setup_time"][i]
            if (
                not all(math.isfinite(z) for z in (q, stock, b))
                or min(q, stock) < -TOL
                or min(abs(b), abs(1 - b)) > TOL
                or abs(previous + q - d[t] - stock) > TOL
                or q > max(0, (c - s) / p) * round(b) + TOL
            ):
                raise ValueError(f"Invalid balance, bounds or setup at {i},{t}")
            load += p * q + s * round(b)
            cost += a["setup_cost"][i] * round(b) + a["holding_cost"][i] * stock
        if load > c + TOL:
            raise ValueError(f"Capacity exceeded at {t}")
    if not math.isclose(cost, plan["objective"], abs_tol=TOL, rel_tol=1e-9):
        raise ValueError("Objective mismatch")
    return cost


def finite(v):
    return v if math.isfinite(v) and abs(v) < GRB.INFINITY else None


def bound(m):
    try:
        return finite(m.ObjBound)
    except (AttributeError, gp.GurobiError):
        return None


def result(m):
    return {
        "solver_status": m.Status,
        "solver_version": list(gp.gurobi.version()),
        "settings": SETTINGS,
        "runtime": m.Runtime,
        "work": m.Work,
        "bound": bound(m) if m.Status != GRB.INFEASIBLE else None,
        "incumbent": m.ObjVal if m.SolCount else None,
        "gap": finite(m.MIPGap) if m.SolCount else None,
    }


def solve(a, folder):
    """Write a unique IIS only on a proof. Missing or partial feedback remains explicit."""
    sid = uuid4().hex
    m, x, h, y = build_model(a)
    with m:
        configure(m)
        m.optimize()
        r = dict(
            result(m),
            solve_id=sid,
            input_digest=input_digest(a),
            model_version=MODEL_VERSION,
            status="unresolved",
            iis_seconds=None,
        )
        if m.SolCount:
            plan = {
                "objective": m.ObjVal,
                "optimal": m.Status == GRB.OPTIMAL,
                "gap": r["gap"],
                "solver_status": m.Status,
            }
            for name, var in [("production", x), ("inventory", h), ("setup", y)]:
                plan[name] = [
                    [var[i, t].X for t in range(a["num_periods"])] for i in range(a["num_products"])
                ]
            plan["checked_cost"] = audit(a, plan)
            r.update(status="feasible", plan=plan)
        elif m.Status == GRB.INFEASIBLE:
            r["status"] = "infeasible"
            start = time.monotonic()
            try:
                m.computeIIS()
                path = Path(folder) / (sid + ".ilp")
                path.parent.mkdir(parents=True, exist_ok=True)
                m.write(str(path))
                raw = path.read_bytes()
                if not raw:
                    raise ValueError("Empty IIS")
                r.update(iis_sha256=digest(raw), minimal=bool(m.IISMinimal))
            except (gp.GurobiError, OSError, ValueError) as e:
                r["iis_error"] = str(e)
            r["iis_seconds"] = time.monotonic() - start
        return r


def verified_iis(a, r, folder):
    if (
        r["status"] != "infeasible"
        or r.get("model_version") != MODEL_VERSION
        or input_digest(a) != r.get("input_digest")
        or not r.get("minimal")
    ):
        raise ValueError("Unverified or nonminimal IIS. Re-solve explicitly.")
    raw = (Path(folder) / (r["solve_id"] + ".ilp")).read_bytes()
    if digest(raw) != r.get("iis_sha256"):
        raise ValueError("IIS digest mismatch")
    return raw.decode()


def reference(a, folder):
    """No original-capacity M. Remove surplus production to bound x by future demand."""
    if any(a["initial_inventory"]):
        raise ValueError("Zero inventory required")
    N, T = range(a["num_products"]), range(a["num_periods"])
    w = sum(row[1] for row in loads(a))
    lo, hi = interval(w, len(T))
    with gp.Model() as m:
        configure(m)
        c = m.addVars(T, vtype="I", lb=1)
        delta = m.addVar()
        x = m.addVars(N, T)
        h = m.addVars(N, T)
        y = m.addVars(N, T, vtype="B")
        m.setObjective(delta, GRB.MINIMIZE)
        # Exact integer equivalents avoid float rounding at band endpoints.
        m.addConstr(c.sum() >= lo)
        m.addConstr(c.sum() <= hi)
        for t, old in enumerate(a["capacity"]):
            m.addConstr(c[t] - old <= old * delta)
            m.addConstr(old - c[t] <= old * delta)
            m.addConstr(
                gp.quicksum(
                    a["production_time"][i] * x[i, t] + a["setup_time"][i] * y[i, t] for i in N
                )
                <= c[t]
            )
            for i, d in enumerate(a["demand"]):
                m.addConstr(x[i, t] + (h[i, t - 1] if t else 0) == d[t] + h[i, t])
                m.addConstr(x[i, t] <= sum(d[t:]) * y[i, t])
        m.optimize()
        record = dict(
            result(m),
            status="unresolved",
            input_digest=input_digest(a),
            model_version=MODEL_VERSION,
            interval=[lo, hi],
            vector=None,
        )
        if m.Status == GRB.INFEASIBLE:
            record["status"] = "impossible"
        elif m.SolCount:
            vec = [round(c[t].X) for t in T]
            record["vector"] = vec
            check = solve(candidate(a, vec), folder)
            record["verification"] = check
            if check["status"] == "feasible" and lo <= sum(vec) <= hi:
                record["distortion"] = max(
                    abs(v - o) / o for v, o in zip(vec, a["capacity"], strict=True)
                )
                proven = (
                    m.Status == GRB.OPTIMAL
                    and record["bound"] is not None
                    and abs(record["distortion"] - record["bound"]) <= 1e-7
                )
                record["status"] = "optimal" if proven else "attainable"
        return record
