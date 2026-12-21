"""Fresh, serial Gurobi models. The adapter only adds explicit closing stock equalities."""

import inspect
import math
import time

from .design import FIRST, SECOND, check, instance, sha
from .parse import solver_input


def builder_hash():
    from clsp.solver import build_model

    return sha(inspect.getsource(build_model))


def close(x, y):
    return math.isclose(x, y, abs_tol=1e-4, rel_tol=1e-8)


def verify(a, plan, objective, bound=None, optimal=False):
    a = solver_input(a)
    n, t = a["num_products"], a["num_periods"]
    check(
        all(
            len(plan[k]) == n and all(len(row) == t for row in plan[k])
            for k in ["production", "inventory", "setup"]
        ),
        "plan shape",
    )
    errors = {}
    cost = 0
    periods = []
    setups = 0

    def track(k, v, *idx):
        if k not in errors or v > errors[k][0]:
            errors[k] = [v, *idx]

    for j, c in enumerate(a["capacity"]):
        load = setup = 0
        for i in range(n):
            x, h, b = (plan[k][i][j] for k in ("production", "inventory", "setup"))
            check(
                all(type(z) in (int, float) and math.isfinite(z) for z in (x, h, b)),
                f"nonfinite {i},{j}",
            )
            y = round(b)
            p, s = a["production_time"][i], a["setup_time"][i]
            prev = plan["inventory"][i][j - 1] if j else a["initial_inventory"][i]
            track("opening", abs(a["initial_inventory"][i]), i)
            track("nonnegative", max(0, -x, -h), i, j)
            track("binary", max(abs(y - b), -y, y - 1), i, j)
            track("link", max(0, x - max(0, (c - s) / p) * y), i, j)
            track("balance", abs(prev + x - a["demand"][i][j] - h), i, j)
            if j == t - 1:
                track("closing", abs(h), i)
            load += p * x
            setup += s * y
            setups += y
            cost += a["setup_cost"][i] * y + a["holding_cost"][i] * h
        track("capacity", max(0, load + setup - c), j)
        periods.append(
            dict(
                period=j + 1,
                production=load,
                setup=setup,
                used=load + setup,
                capacity=c,
                slack=c - load - setup,
            )
        )
    for k, row in errors.items():
        check(row[0] <= 1e-5, f"{k} residual/index {row}")
    check(
        math.isfinite(objective) and close(cost, objective),
        f"objective residual {abs(cost - objective)}",
    )
    check(
        bound is None
        or (math.isfinite(bound) and (bound <= objective or close(bound, objective))),
        "invalid bound",
    )
    if optimal:
        check(bound is not None and close(objective, bound), "optimality bound")
    used = sum(r["used"] for r in periods)
    total = sum(a["capacity"])
    return dict(
        residuals=errors,
        objective_error=abs(cost - objective),
        periods=periods,
        setup_count=setups,
        used=used,
        available=total,
        slack=total - used,
        actual_pct=100 * used / total if total else None,
    )


def classification(code, count):
    if code == 3 and not count:
        return "infeasible"
    if code not in (2, 9, 16):
        return "solver_error"
    if count:
        return "optimal" if code == 2 else "feasible_unproven"
    return "unresolved" if code != 2 else "solver_error"


def solve(a, stage, policy=None, start=None, clock=time.monotonic):
    import gurobipy as gp

    from clsp.solver import build_model

    data = solver_input(a)
    params = dict(FIRST if stage == 1 else SECOND)
    if stage == "offline":
        params = dict(FIRST, TimeLimit=policy["cap"])
        del params["WorkLimit"]
    t0 = clock()
    model, *vars_ = build_model(data)
    with model as m:
        for i in range(data["num_products"]):
            m.addConstr(vars_[1][i, data["num_periods"] - 1] == 0, name=f"closing_{i}")
        for k, v in params.items():
            m.setParam(k, v)
        if start is not None:
            for k, vs in zip(["production", "inventory", "setup"], vars_):
                for (i, t), v in vs.items():
                    v.Start = start[k][i][t]
        build = clock() - t0
        progress = {}

        def sample(m, where):
            if (
                where == gp.GRB.Callback.MIP
                and not progress
                and m.cbGet(gp.GRB.Callback.RUNTIME) >= 60
            ):
                progress.update(
                    elapsed=m.cbGet(gp.GRB.Callback.RUNTIME),
                    incumbent=finite(m.cbGet(gp.GRB.Callback.MIP_OBJBST)),
                    bound=finite(m.cbGet(gp.GRB.Callback.MIP_OBJBND)),
                )

        def finite(v):
            return v if abs(v) < gp.GRB.INFINITY and math.isfinite(v) else None

        if stage == "offline":
            m.optimize(sample)
        else:
            m.optimize()
        status = classification(m.Status, m.SolCount)
        r = dict(
            stage=stage,
            status=status,
            code=m.Status,
            solutions=m.SolCount,
            objective=None,
            gap=None,
            bound=finite(m.ObjBound) if hasattr(m, "ObjBound") else None,
            runtime_s=m.Runtime,
            work=m.Work,
            nodes=m.NodeCount,
            build_s=build,
            check_s=0,
            settings=params,
            solver=list(gp.gurobi.version()),
            heuristics=m.Params.Heuristics,
            model_sha=sha(builder_hash() + inspect.getsource(solve)),
            input_sha=sha(instance(a)),
            start=start is not None,
            at60=progress or None,
        )
        if m.SolCount:
            r.update(
                objective=m.ObjVal,
                gap=finite(m.MIPGap),
                plan={
                    k: [
                        [v[i, j].X for j in range(data["num_periods"])]
                        for i in range(data["num_products"])
                    ]
                    for k, v in zip(["production", "inventory", "setup"], vars_)
                },
            )
            t0 = clock()
            try:
                r["check"] = verify(
                    a, r["plan"], r["objective"], r["bound"], status == "optimal"
                )
            except ValueError as exc:
                r.update(status="invalid_plan", error=str(exc))
            r["check_s"] = clock() - t0
        return r


def recheck(a, r):
    check(sha(instance(a)) == r["input_sha"], "changed solver input")
    check(r["status"] == classification(r["code"], r["solutions"]), "solver state")
    if r["solutions"]:
        check(
            r["check"]
            == verify(
                a, r["plan"], r["objective"], r["bound"], r["status"] == "optimal"
            ),
            "plan mismatch",
        )


def combine(a, stages):
    for r in stages:
        recheck(a, r)
    check(
        all(
            s["status"] not in ("infeasible", "invalid_plan", "solver_error")
            for s in stages
        ),
        "conflicting solve",
    )
    best = min((r for r in stages if r.get("check")), key=lambda r: r["objective"])
    bound = max((r["bound"] for r in stages if r["bound"] is not None), default=None)
    obj = best["objective"]
    check(bound is None or bound <= obj or close(bound, obj), "inconsistent bounds")
    gap = None if bound is None else max(0, obj - bound)
    return dict(
        stage=best["stage"],
        objective=obj,
        bound=bound,
        absolute_gap=gap,
        relative_gap=gap / abs(obj)
        if obj and gap is not None
        else (0 if gap == 0 else None),
        status="optimal"
        if any(r["status"] == "optimal" for r in stages)
        else "feasible_unproven",
    )
