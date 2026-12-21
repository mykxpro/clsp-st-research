"""Lossless first-answer parser. Keep delivery, scoring, specification and solver gates separate."""

import json
from decimal import Decimal

from .design import COSTS, HOLD, KEYS, TIMES, factors, instance


def decimal(s):
    v = Decimal(s)
    if not v.is_finite() or len(s) > 128 or abs(v.as_tuple().exponent) > 256:
        raise ValueError("unsafe_number")
    return int(v) if v == v.to_integral() else v


class Object(dict):
    def __init__(self, pairs):
        self.duplicates = []
        for k, v in pairs:
            if k in self:
                self.duplicates.append(k)
            self[k] = v


def decode(s):
    if len(s) > 262144:
        raise ValueError("resource_limit")
    try:
        return json.loads(
            s,
            object_pairs_hook=Object,
            parse_float=decimal,
            parse_int=decimal,
            parse_constant=decimal,
        )
    except json.JSONDecodeError as e:
        if e.msg == "Extra data":
            raise ValueError(
                "multiple_objects" if s[e.pos :].startswith("{") else "wrapper"
            ) from None
        raise ValueError(
            "wrapper" if "{" in s and not s.lstrip().startswith("{") else "non_json"
        ) from None
    except (RecursionError, ArithmeticError, OverflowError):
        raise ValueError("resource_limit") from None


def assess(g, text, finish="stop", failure=None):
    f = factors(g)
    n = f["n"]
    errors = []

    def issue(kind, path):
        errors.append([kind, path])

    ok = not failure and finish == "stop"
    flags = dict(
        delivery_ok=bool(ok),
        cutoff=finish == "length",
        final_present=isinstance(text, str) and bool(text.strip()),
        json_object_ok=False,
        structure_ok=False,
        spec_ok=None,
        model_ready=False,
        demand_scorable=False,
        novel_physical=None,
        verified_feasible=None,
        qualified=False,
        errors=errors,
        skip_reason=None,
    )

    def done(a=None, d=None):
        flags["first_failure"] = errors[0] if errors else None
        flags["skip_reason"] = (
            None
            if flags["model_ready"]
            else next((e[0] for e in errors if e[0] != "cutoff"), "not_ready")
        )
        flags["demand_scorable"] = d is not None
        return flags, a, d

    if failure:
        issue(failure, "$")
        return done()
    if not ok:
        issue("cutoff" if finish == "length" else "unexpected_finish", "$")
    if not flags["final_present"]:
        flags["delivery_ok"] = False
        issue("absent_final", "$")
        return done()
    try:
        obj = decode(text)
    except ValueError as exc:
        issue(str(exc), "$")
        return done()
    if not isinstance(obj, Object):
        issue("non_object", "$")
        return done()
    for k in obj.duplicates:
        issue("duplicate_key", k if k in KEYS else "$")
    # Duplicate nested keys invalidate even non-standard additional objects.
    stack = list(obj.values())
    nested = False
    while stack:
        item = stack.pop()
        if isinstance(item, Object):
            if item.duplicates:
                nested = True
                issue("duplicate_key", "$.*")
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    flags["json_object_ok"] = not obj.duplicates and not nested
    if set(obj) != set(KEYS):
        issue("wrong_field_set", "$")
    shapes = {
        KEYS[0]: (),
        KEYS[1]: (),
        "demand": (n, 20),
        "capacity": (20,),
        **{k: (n,) for k in KEYS[4:]},
    }

    def shape(v, dims, path):
        if not dims:
            if type(v) in (int, Decimal):
                return True
            issue("nonnumeric", path)
            return False
        if not isinstance(v, list) or len(v) != dims[0]:
            issue("shape", path)
            return False
        return all([shape(a, dims[1:], f"{path}[{i}]") for i, a in enumerate(v)])

    valid = {k: shape(obj[k], dims, k) for k, dims in shapes.items() if k in obj}
    d = (
        obj.get("demand")
        if valid.get("demand") and "demand" not in obj.duplicates
        else None
    )
    if d is not None and min(map(min, d)) < 0:
        issue("negative_demand", "demand")
        d = None
    for k, v in zip(KEYS, [n, 20]):
        if obj.get(k) != v:
            issue("dimension", k)
            valid[k] = False
    complete = all(valid.get(k) and k not in obj.duplicates for k in KEYS)
    flags["structure_ok"] = bool(
        complete and set(obj) == set(KEYS) and not obj.duplicates
    )
    if not complete:
        return done(d=d)
    a = {k: obj[k] for k in KEYS}
    violations = []

    def rule(ok, p):
        if not ok:
            violations.append(p)
            issue("domain", p)

    for i, row in enumerate(a["demand"]):
        rule(any(v > 0 for v in row), f"demand[{i}]")
        for j, v in enumerate(row):
            rule(
                type(v) is int
                and (
                    (75 <= v <= 124 or (j < 4 and v == 0))
                    if f["variability"] == "low"
                    else 0 <= v <= 199
                ),
                f"demand[{i}][{j}]",
            )
    for k, allowed in zip(
        KEYS[3:], ([f["capacity"]], [1], TIMES[f["s"]], COSTS[f["tbo"]], HOLD, [0])
    ):
        for i, v in enumerate(a[k]):
            rule(v in allowed, f"{k}[{i}]")
    flags["spec_ok"] = not violations
    for k in KEYS[2:]:
        vals = [v for row in a[k] for v in row] if k == "demand" else a[k]
        for i, v in enumerate(vals):
            if (
                v < 0
                or v > 10**9
                or (v and (v < Decimal("1e-8") or Decimal(str(float(v))) != v))
                or (k == "production_time" and v <= 0)
                or (k == "initial_inventory" and v != 0)
            ):
                issue("unsafe_model_input", f"{k}[{i}]")
    if min(a["production_time"]) > 0 and max(a["capacity"]) > 10**12 * min(
        a["production_time"]
    ):
        issue("unsafe_link", "production_time")
    flags["model_ready"] = not any(k.startswith("unsafe") for k, p in errors)
    return done(a, d)


def solver_input(a):
    return json.loads(instance(a))
