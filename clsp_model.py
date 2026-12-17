"""Build and solve the fixed CLSP-ST formulation with Gurobi."""

import json
import sys
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB

from clsp.instances import input_digest, production_workload, validate_instance
from clsp.paths import (
    candidate_files,
    candidate_name,
    has_current_iis,
    iis_path_for,
    latest_version,
    resolve_instance,
)
from experiment_history import (
    existing_record,
    log_event,
    operation,
    record_candidate,
    recorded_measurements,
)


def build_model(instance):
    """Build the CLSP-ST model and return its decision variables."""
    # IIS names use zero-based product and period indices. Printed tables start at one.
    products = range(instance["num_products"])
    periods = range(instance["num_periods"])
    demand = instance["demand"]
    capacity = instance["capacity"]
    production_time = instance["production_time"]
    setup_time = instance["setup_time"]
    setup_cost = instance["setup_cost"]
    holding_cost = instance["holding_cost"]
    initial_inventory = instance["initial_inventory"]

    # Define production, inventory, and setup decisions.
    model = gp.Model("CLSP-ST")
    production = model.addVars(products, periods, lb=0, vtype=GRB.CONTINUOUS, name="production")
    inventory = model.addVars(products, periods, lb=0, vtype=GRB.CONTINUOUS, name="inventory")
    setup = model.addVars(products, periods, vtype=GRB.BINARY, name="setup")

    # Minimise setup and inventory holding costs.
    model.setObjective(
        gp.quicksum(
            setup_cost[i] * setup[i, t] + holding_cost[i] * inventory[i, t]
            for i in products
            for t in periods
        ),
        GRB.MINIMIZE,
    )

    # Meet each period's demand without backlogging.
    for i in products:
        for t in periods:
            previous_inventory = initial_inventory[i] if t == 0 else inventory[i, t - 1]
            model.addConstr(
                previous_inventory + production[i, t] == demand[i][t] + inventory[i, t],
                name=f"inventory_balance_{i}_{t}",
            )

    # Production time and setup time draw from the same capacity.
    for t in periods:
        model.addConstr(
            gp.quicksum(
                production_time[i] * production[i, t] + setup_time[i] * setup[i, t]
                for i in products
            )
            <= capacity[t],
            name=f"capacity_{t}",
        )

    # A product needs a setup whenever its production is positive. Even if it
    # had the machine to itself, the setup would consume part of that period.
    for i in products:
        for t in periods:
            max_production = max(0, (capacity[t] - setup_time[i]) / production_time[i])
            model.addConstr(
                production[i, t] <= max_production * setup[i, t], name=f"setup_link_{i}_{t}"
            )

    return model, production, inventory, setup


def solve_instance(instance_path=None, *, recovery=False, measurements=None):
    """Solve one candidate and preserve the result of every invocation."""
    with operation("solve", selected=instance_path, recovery=recovery) as event:
        path = latest_version() if instance_path is None else resolve_instance(instance_path)
        event["filename"] = candidate_name(path)
        contents = path.read_bytes()
        instance = json.loads(contents)
        validate_instance(instance)
        event["input_sha256"] = input_digest(instance)

        result = _optimise(path, instance)
        if not path.is_file() or path.read_bytes() != contents:
            iis_path_for(path).unlink(missing_ok=True)
            raise RuntimeError(f"{path.name} changed during the solve. Rerun it before repair.")

        event["result"] = record_candidate(
            path, instance, result=result, reconstructed=recovery, measurements=measurements
        )
        event["solve_seconds"] = result["solve_seconds"]
        return result


def _optimise(instance_path, instance):
    iis_path = iis_path_for(instance_path)
    print(f"Testing: {instance_path}")
    utilisation = production_workload(instance) / sum(instance["capacity"])
    print(f"Nominal utilisation: {utilisation:.2%}")

    model, production, inventory, setup = build_model(instance)
    with model:
        model.Params.TimeLimit = 60
        model.Params.DualReductions = 0

        # A new solve invalidates the previous IIS for this candidate.
        iis_path.unlink(missing_ok=True)
        model.optimize()
        solve_seconds = model.Runtime

        if model.Status == GRB.INFEASIBLE:
            feasibility = "Infeasible"
            print("\nInstance is INFEASIBLE.")
            print("Computing IIS...")
            model.computeIIS()

            print("\nConflicting constraints:")
            for constraint in model.getConstrs():
                if constraint.IISConstr:
                    print(constraint.ConstrName)

            iis_path.parent.mkdir(parents=True, exist_ok=True)
            model.write(str(iis_path))
            print(f"IIS saved: {iis_path}")
            if not model.IISMinimal:
                print("Warning: IIS minimality has not been established.")

        elif model.SolCount > 0:
            feasibility = "Feasible"
            print("\nInstance is FEASIBLE.")
            print(f"Optimality proven: {model.Status == GRB.OPTIMAL}")
            print(f"Objective value: {model.ObjVal:.2f}")

            for t in range(instance["num_periods"]):
                print(f"\nPeriod {t + 1}")
                for i in range(instance["num_products"]):
                    print(
                        f"Product {i + 1}: production={production[i, t].X:.2f}, "
                        f"inventory={inventory[i, t].X:.2f}, setup={setup[i, t].X:.0f}"
                    )

        else:
            feasibility = "Undetermined"
            print("\nFeasibility could not be determined.")
            print(f"Gurobi status: {model.Status}")

        return {
            "total_capacity": sum(instance["capacity"]),
            "utilisation": utilisation,
            "feasibility": feasibility,
            "objective": model.ObjVal if model.SolCount > 0 else None,
            "solver_status": model.Status,
            "optimal": int(model.Status == GRB.OPTIMAL) if model.SolCount else None,
            "solve_seconds": solve_seconds,
        }


def recover_results():
    """Solve missing or unfinished candidates without calling the LLM."""
    counts = {"recovered": 0, "skipped": 0, "errors": 0}
    with operation("recovery") as event:
        measurements = recorded_measurements()
        for path in candidate_files():
            try:
                instance = json.loads(path.read_bytes())
                previous = existing_record(path, instance)
                # A missing or stale IIS prevents a repair, even with a valid CSV row.
                status = previous["feasibility"] if previous else None
                if status == "Feasible" or (status == "Infeasible" and has_current_iis(path)):
                    counts["skipped"] += 1
                    continue
                solve_instance(path, recovery=True, measurements=measurements)
                counts["recovered"] += 1
            except (OSError, ValueError, TypeError, RuntimeError, gp.GurobiError) as error:
                counts["errors"] += 1
                print(f"Could not recover {path.name}: {error}")
                log_event("recovery_file_error", filename=path.name, error=str(error))
        event.update(counts)
    return counts


if __name__ == "__main__":
    try:
        path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
        solve_instance(path)
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(str(error)) from None
