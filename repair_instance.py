"""Propose one capacity-only repair using the latest candidate and its raw IIS."""

import json
import sys

from clsp.instances import (
    TARGET_RANGE,
    TARGET_UTILISATION,
    fixed_parameters_match,
    input_digest,
    production_workload,
    validate_instance,
)
from clsp.llm import (
    LLM_MODEL,
    REPAIR_MAX_TOKENS,
    REPAIR_REASONING,
    parse_instance_json,
    request_instance_json,
)
from clsp.paths import (
    candidate_name,
    has_current_iis,
    iis_path_for,
    instance_identity,
    latest_version,
    save_candidate,
)
from experiment_history import (
    existing_record,
    load_repair_history,
    operation,
    record_candidate,
)

MAX_REPAIRS = 3  # Saved candidates plus token-limit failures per original.

REPAIR_SYSTEM_PROMPT = """
You are an Operations Research expert specialising in the Capacitated
Lot Sizing Problem with Setup Times (CLSP-ST).
Repair an infeasible benchmark instance using mathematical solver feedback.
Production time and setup time both consume capacity.
Demand must be satisfied without backlogging.
Inventory may be carried forward between periods.
Return only valid JSON without explanations or Markdown.
"""


class RepairLimitReached(RuntimeError):
    """The selected experiment already has the maximum number of repairs."""


class RepairTokenLimit(ValueError):
    """A truncated model response used one attempt without producing a candidate."""


class NoCurrentIIS(FileNotFoundError):
    """The latest candidate needs a proven infeasible solve before repair."""


def repair_prompt(instance, iis, workload, total_capacity, original_utilisation):
    """Build the repair prompt with the current instance and raw IIS."""
    return f"""
Gurobi found the following CLSP-ST instance infeasible.

CURRENT INFEASIBLE INSTANCE:
{json.dumps(instance, indent=4)}

GUROBI IIS:
{iis}

CURRENT STATISTICS:
Total production workload: {workload}
Total available capacity: {total_capacity}
Nominal utilisation: {original_utilisation:.2%}
Target nominal utilisation: 90%

REPAIR REQUIREMENTS:
1. Modify ONLY the capacity array.
2. Preserve all other parameters exactly.
3. Make the instance mathematically feasible.
4. Target nominal utilisation between 89% and 91%.
5. Account for both production times and setup times.
6. Capacity values must be positive integers.
7. Consider cumulative demand across periods.
8. Return the complete repaired JSON instance.

Nominal utilisation = total production workload / total capacity.
Use the IIS information to guide your repair.
"""


def validate_repair(output, instance):
    """Return the proposed capacities after checking all fixed parameters."""
    repaired = parse_instance_json(output)
    if not isinstance(repaired, dict) or repaired.keys() != instance.keys():
        raise ValueError("JSON fields were modified.")
    validate_instance(repaired)
    for key in instance:
        if key != "capacity" and repaired[key] != instance[key]:
            raise ValueError(f"Forbidden modification: {key}")

    capacity = repaired["capacity"]
    if any(type(c) is not int or c <= 0 for c in capacity):
        raise ValueError("Capacity must contain positive integers.")

    return capacity


def _request_capacity(instance, user_prompt, attempt, event):
    """Only token exhaustion and saved candidates consume the repair budget."""
    output, elapsed = request_instance_json(
        REPAIR_SYSTEM_PROMPT,
        user_prompt,
        temperature=event["temperature"],
        max_tokens=REPAIR_MAX_TOKENS,
        model=event["model"],
        reasoning_effort=event["configured_reasoning"],
        event=event,
    )
    event.update(phase="validation", llm_seconds=elapsed)
    if event.get("finish_reason") == "length":
        event["repair_attempt"] = attempt
        raise RepairTokenLimit(
            f"Repair {attempt}/{MAX_REPAIRS} failed at the token limit. "
            f"No candidate saved. Remaining attempts: {MAX_REPAIRS - attempt}."
        )

    try:
        return validate_repair(output, instance)
    except (ValueError, TypeError) as error:
        raise ValueError(f"Repair validation failed: {error}") from None


def _next_attempt(source, digest):
    """Include earlier token failures, even if they left no file on disk."""
    original, version = instance_identity(source)
    used, _ = load_repair_history()
    attempts_used = used.get((candidate_name(source), digest), version)
    if attempts_used >= MAX_REPAIRS:
        raise RepairLimitReached(f"All {MAX_REPAIRS} repair attempts used for {original.name}.")
    attempt = attempts_used + 1
    output_path = original.with_name(f"{original.stem}_repaired_{attempt:03d}.json")
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite {output_path}.")
    return attempt, output_path


def _print_summary(event, instance, capacity, input_utilisation, utilisation):
    """Report the proposed change separately from the subsequent solver check."""
    print("\n--- Repair results ---")
    print(f"Repair model: {event['result']['llm_model']}")
    print(f"Input capacity: {instance['capacity']}")
    print(f"Proposed capacity: {capacity}")
    print(f"Input nominal utilisation: {input_utilisation:.2%}")
    print(f"Repaired nominal utilisation: {utilisation:.2%}")
    print(f"Deviation: {abs(utilisation - TARGET_UTILISATION) * 100:.2f} percentage points")
    print(f"Utilisation target met: {TARGET_RANGE[0] <= utilisation <= TARGET_RANGE[1]}")
    print("Parameter preservation: passed")
    print("Mathematical feasibility: not yet tested")
    print(f"Repair time: {event['llm_seconds']:.2f} seconds")
    print(f"Repair candidate saved: {event['filename']}")


def repair_instance(selected_path=None, *, model=None, reasoning_effort=REPAIR_REASONING):
    """Repair the latest version, defaulting to the original generator when known."""
    temperature = 0.3
    with operation(
        "repair",
        selected=selected_path,
        model=model,
        temperature=temperature,
        max_tokens=REPAIR_MAX_TOKENS,
        configured_reasoning=reasoning_effort,
        skip_exceptions=(NoCurrentIIS, RepairLimitReached),
    ) as event:
        event["phase"] = "eligibility"
        source = latest_version(selected_path)
        original, _ = instance_identity(source)
        event["input"] = candidate_name(source)
        iis_path = iis_path_for(source)

        if not has_current_iis(source):
            raise NoCurrentIIS(
                f"No current IIS for {source.name}. If it is feasible, the experiment is complete. "
                f"Otherwise solve {source.name} before requesting a repair."
            )
        instance = json.loads(source.read_bytes())
        original_instance = json.loads(original.read_bytes())
        validate_instance(instance)

        # Check that earlier repairs kept the original fixed parameters.
        if not fixed_parameters_match(instance, original_instance):
            raise ValueError("Current candidate does not preserve the original fixed parameters.")

        event["input_sha256"] = input_digest(instance)
        previous = existing_record(source, instance)
        if previous is None or previous["feasibility"] != "Infeasible":
            raise NoCurrentIIS(
                f"Solve {source.name} first. Repair requires a recorded infeasible solve."
            )

        attempt, output_path = _next_attempt(source, event["input_sha256"])
        if model is None:
            generator = existing_record(original, original_instance)
            model = (generator or {}).get("llm_model") or LLM_MODEL
        event["model"] = model
        iis = iis_path.read_text()
        print(f"Repair {attempt}/{MAX_REPAIRS}: {source.name}")
        print(f"Using IIS: {iis_path.name}")

        workload = production_workload(instance)
        total_capacity = sum(instance["capacity"])
        input_utilisation = workload / total_capacity
        user_prompt = repair_prompt(instance, iis, workload, total_capacity, input_utilisation)
        event["phase"] = "request"
        capacity = _request_capacity(instance, user_prompt, attempt, event)

        # Carry forward the stored parameter values and types.
        repaired = {**instance, "capacity": capacity}
        print(json.dumps(repaired, indent=2))
        utilisation = workload / sum(capacity)
        if (
            latest_version(original) != source
            or input_digest(json.loads(source.read_bytes())) != event["input_sha256"]
            or input_digest(json.loads(original.read_bytes())) != input_digest(original_instance)
            or not has_current_iis(source)
            or iis_path.read_text() != iis
        ):
            raise RuntimeError("The input changed during repair. Solve the latest candidate again.")
        event.update(phase="save", filename=candidate_name(output_path))
        save_candidate(output_path, repaired)
        event["repair_attempt"] = attempt
        event["result"] = record_candidate(
            output_path,
            repaired,
            llm_model=event.get("response_model") or model,
            llm_seconds=event["llm_seconds"],
            reasoning_effort=event.get("reasoning_effort"),
        )

        _print_summary(event, instance, capacity, input_utilisation, utilisation)
        return output_path


if __name__ == "__main__":
    try:
        selected_path = sys.argv[1] if len(sys.argv) > 1 else None
        candidate = repair_instance(selected_path)
        print(f"Next: python clsp_model.py {candidate}")
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from None
