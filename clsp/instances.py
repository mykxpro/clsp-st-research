"""Validation and metrics shared by generation, repair, solving and reporting."""

import hashlib
import json
from math import isfinite

TARGET_UTILISATION = 0.90
TARGET_RANGE = (0.89, 0.91)
FIELDS = {
    "num_products",
    "num_periods",
    "demand",
    "capacity",
    "production_time",
    "setup_time",
    "setup_cost",
    "holding_cost",
    "initial_inventory",
}


def input_digest(instance):
    """Match the same input across formatting changes and notebook restarts."""
    content = json.dumps(instance, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


def production_workload(instance):
    """Nominal workload excludes setups. The solver accounts for both."""
    return sum(
        quantity * instance["production_time"][product]
        for product, row in enumerate(instance["demand"])
        for quantity in row
    )


def fixed_parameters_match(instance, original):
    """Capacity is the only parameter that a repair may change."""
    return instance.keys() == original.keys() and all(
        instance[key] == original[key] for key in original if key != "capacity"
    )


def _vector(values, size, name, *, integer=False, allow_zero=False):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError(f"{name} must contain {size} values.")
    types = (int,) if integer else (int, float)
    for value in values:
        # bool is an int subclass, but true and false are invalid coefficients.
        if (
            type(value) not in types
            or not isfinite(value)
            or value < 0
            or (not allow_zero and value == 0)
        ):
            sign = "nonnegative" if allow_zero else "positive"
            kind = "integers" if integer else "numbers"
            raise ValueError(f"{name} must contain finite {sign} {kind}.")


def validate_instance(instance, *, benchmark=False, dimensions=(3, 5)):
    """Check solver inputs, with stricter dimensions and values for LLM benchmarks."""
    if not isinstance(instance, dict) or not FIELDS.issubset(instance):
        raise ValueError("Missing or invalid CLSP-ST fields.")
    if benchmark and instance.keys() != FIELDS:
        raise ValueError("Unexpected benchmark fields.")

    products, periods = instance["num_products"], instance["num_periods"]
    if any(type(n) is not int or n <= 0 for n in (products, periods)):
        raise ValueError("Product and period counts must be positive integers.")
    if benchmark and (products, periods) != dimensions:
        raise ValueError(f"Expected {dimensions[0]} products and {dimensions[1]} periods.")

    demand = instance["demand"]
    if not isinstance(demand, list) or len(demand) != products:
        raise ValueError(f"Demand must contain {products} rows.")
    for i, row in enumerate(demand):
        _vector(row, periods, f"demand[{i}]", integer=benchmark, allow_zero=not benchmark)
    _vector(instance["capacity"], periods, "capacity", integer=benchmark, allow_zero=not benchmark)
    if not any(instance["capacity"]):
        raise ValueError("Total capacity must be positive to calculate utilisation.")
    _vector(instance["production_time"], products, "production_time")
    for key in ("setup_time", "setup_cost", "holding_cost"):
        _vector(instance[key], products, key, allow_zero=not benchmark)
    _vector(instance["initial_inventory"], products, "initial_inventory", allow_zero=True)
    if benchmark and any(instance["initial_inventory"]):
        raise ValueError("Initial inventory must contain only zeros.")
