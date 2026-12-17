"""Shared actions for Studio, notebooks and command line."""

from collections import defaultdict

from clsp.instances import input_digest

from . import design as d
from .analysis import case_rows, export, summary
from .study import Study, status


def next_arm(study, key, branches):
    """Assignment depends only on the seeded order and branch progress."""
    return next(
        (a for a in study.slots[key]["order"] if a in branches and status(branches[a]) == "ready"),
        None,
    )


def view(study, key=None, arm=None):
    state = study.read()
    tables = case_rows(study, state)
    by_case = defaultdict(dict)
    for r in tables["outcomes"]:
        by_case[r["case"]][r["arm"]] = r
    slots = []
    for row in study.spec["slots"]:
        k = row["case"]
        c = state["cases"].get(k)
        generation = state["generations"].get(k, {})
        label = generation.get("outcome", "unstarted")
        metrics = {}
        if c:
            label = c["solves"][c["initial"]]["status"] if c["initial"] else "pending"
            metrics = {
                name: c["metrics"][name]
                for name in ("utilisation_pct", "domain", "target", "first_margin")
            }
        comparisons = {
            a: {name: r.get(name) for name in ("status", "joint", "calls", "utilisation_pct")}
            for a, r in by_case[k].items()
        }
        reference = by_case[k].get("A", {}).get("reference")
        needs_work = label in (
            "pending",
            "unresolved",
            "delivery_unknown",
            "interrupted",
            "transport_error",
        )
        if generation.get("acknowledged"):
            needs_work = False
        if comparisons:
            needs_work = any(
                r["recovered"] is None for r in by_case[k].values()
            ) or reference not in ("optimal", "impossible")
        slots.append(
            dict(
                row,
                **metrics,
                status=label,
                repairs=comparisons,
                reference=reference,
                needs_work=needs_work,
                seconds=generation.get("seconds"),
                message=generation.get("error") or row.get("error"),
            )
        )
    next_key = next((x["case"] for x in slots if x["status"] == "unstarted"), None)
    resume = next((x["case"] for x in slots if x["needs_work"]), None)
    key = key or resume or next_key or slots[0]["case"]
    if key not in study.slots:
        raise ValueError("Unknown study case")
    c = state["cases"].get(key)
    branches = c["branches"] if c else {}
    active = next_arm(study, key, branches)
    arm = arm or active or next(iter(study.slots[key]["order"]), None)
    selected = list(by_case[key].values())
    attempts = [
        {
            name: r.get(name)
            for name in (
                "arm",
                "attempt",
                "outcome",
                "proposal",
                "invalid_vector",
                "seconds",
                "error",
                "completion_tokens",
            )
        }
        for r in tables["calls"]
        if r["case"] == key
    ]
    error = None
    try:
        if branches and status(branches[arm]) != "ready":
            last = branches[arm]["calls"][-1]
            preview = {
                k: last[k] for k in ("system", "prompt", "settings", "prompt_sha256", "request_id")
            }
        else:
            preview = study.preview(key, arm if branches else None, state)
    except (ValueError, OSError) as exc:
        error = str(exc)
        preview = {}
    return {
        "case": key,
        "arm": arm,
        "active": active,
        "started": bool(state["cases"] or state["generations"]),
        "resume": resume,
        "attempts": attempts,
        "original_capacity": c["original"]["capacity"] if c else None,
        "slots": slots,
        "next": next_key,
        "preview": preview,
        "error": error,
        "outcomes": selected,
        "summary": summary(study, tables),
        "status": next(r["status"] for r in slots if r["case"] == key),
    }


def dispatch(study, action="view", key=None, arm=None, attempt=None, reason=None):
    if action == "view":
        return view(study, key, arm)
    if action == "plan":
        return study.spec
    if action == "report":
        return summary(study, case_rows(study, study.read()))
    if action == "export":
        return export(study)
    if key not in study.slots:
        raise ValueError("Select an explicit case ID")
    if action == "solve":
        return study.solve(key, reason)
    if action == "reference":
        return study.reference(key)
    if action == "generate":
        return study.generate(key)
    if action == "repair":
        branches = study.read()["cases"].get(key, {}).get("branches", {})
        if not arm or arm != next_arm(study, key, branches):
            raise ValueError("Use the next scheduled arm")
        return study.repair(key, arm, attempt)
    if action == "recover":
        return study.recover(key, arm, reason)
    raise ValueError("Unknown research action")


def web(data):
    kind = data["kind"]
    sizes = {f"{n}x{t}": (n, t) for n, t in d.SIZES}
    size = data.get("size")
    if kind == "formal":
        if size not in sizes:
            raise ValueError("Select one formal size")
    elif kind not in ("historical", "pilot") or size is not None:
        raise ValueError("Invalid study or size")
    study = Study(
        data["study"], kind, data.get("seed", d.SEED), sizes.get(size), data.get("replications")
    )
    action = data.get("action", "view")
    if action == "export":
        if not study.path.is_file():
            raise ValueError("There are no saved results to export")
        export(study)
        return {
            "status": f"Saved summary and four CSV files in research_runs/{study.spec['study']}/exports/"
        }
    if action not in ("view", "solve", "generate", "repair", "reference"):
        raise ValueError("Invalid action")
    # Bind the first explicit launch to the exact preview, including order and prompt hashes.
    if (
        kind == "formal"
        and action == "generate"
        and not study.path.exists()
        and data.get("confirmed_design") != input_digest(study.spec)
    ):
        raise ValueError("Preview and confirm the formal design before the first request")
    key = data.get("case") or None
    arm = data.get("arm") or None
    if arm and arm not in d.ARMS:
        raise ValueError("Invalid arm")
    result = dispatch(study, action, key, arm, data.get("attempt"))
    if kind == "formal" and action == "view":
        result["design_id"] = input_digest(study.spec)
    return result
