"""Generate and validate one numbered CLSP-ST benchmark with a local LLM."""

import json
from dataclasses import asdict
from hashlib import sha256

from clsp import paths
from clsp.history import load_results, operation, record_candidate
from clsp.instances import TARGET_UTILISATION, production_workload, validate_instance
from clsp.llm import (
    GENERATION_MAX_TOKENS,
    GENERATION_REASONING,
    LLM_MODEL,
    parse_instance_json,
    request_instance_json,
)
from clsp.paths import latest_version
from clsp.workflows.controlled import VERSION, Controlled, controlled_brief, measure
from clsp.workflows.generation_report import used_slots

__all__ = ["generate_instance", "latest_version", "next_original", "validate_generated_instance"]

GENERATION_SYSTEM_PROMPT = """
You are an expert in Operations Research.
Generate benchmark instances for the Capacitated Lot Sizing Problem
with Setup Times (CLSP-ST).
There are multiple products, multiple periods and one shared machine.
Both production time and setup time consume machine capacity.
Return only valid JSON, without explanations or Markdown.
"""


def _contract(products, periods):
    return f"""Return exactly these JSON fields:
{{
    "num_products": {products},
    "num_periods": {periods},
    "demand": [],
    "capacity": [],
    "production_time": [],
    "setup_time": [],
    "setup_cost": [],
    "holding_cost": [],
    "initial_inventory": []
}}
Demand is a {products}x{periods} matrix, with one row per product.
Capacity has {periods} values. All other arrays have {products} values.
Do not generate a solution or mathematical code.
"""


def generation_prompt(products=3, periods=5, user_prompt=None, *, controlled=None):
    """Keep the request, JSON contract and validator on the same dimensions."""
    if any(type(n) is not int or n < 1 for n in (products, periods)):
        raise ValueError("Products and periods must be positive integers.")
    contract = _contract(products, periods)
    if controlled is not None:
        if not isinstance(controlled, Controlled) or user_prompt is not None:
            raise ValueError("Controlled v1 requires a design and no custom prompt.")
        return controlled_brief(products, periods, controlled) + "\n\n" + contract
    if user_prompt is None:
        brief = f"Generate one CLSP-ST benchmark instance with:\n- {products} products and {periods} periods"
    else:
        if not isinstance(user_prompt, str) or not user_prompt.strip():
            raise ValueError("Enter a generation prompt.")
        brief = (
            f"{user_prompt.strip()}\n\nRequirements:\n- {products} products and {periods} periods"
        )
    return f"""
{brief}
- Zero initial inventory
- Positive integer demand and capacity
- Positive production and setup times
- Positive setup and holding costs
- Target nominal capacity utilisation of 90%

Nominal utilisation = sum of demand times production time over all
products and periods, divided by total capacity. Exclude setup times.

{contract}"""


GENERATION_USER_PROMPT = generation_prompt()


def next_original():
    """Include older CSV entries even when their JSON files have been moved."""
    return paths.next_original(load_results())


def validate_generated_instance(output, *, dimensions=(3, 5)):
    """Extract the final answer and enforce the generation prompt's schema."""
    instance = parse_instance_json(output)
    validate_instance(instance, benchmark=True, dimensions=dimensions)
    return instance


def generate_instance(
    *,
    model=LLM_MODEL,
    reasoning_effort=GENERATION_REASONING,
    products=3,
    periods=5,
    user_prompt=None,
    controlled=None,
):
    """Generate and save one original instance."""
    prompt = generation_prompt(products, periods, user_prompt, controlled=controlled)
    metadata = {}
    if controlled:
        used = used_slots(controlled.series, model, controlled.phase, controlled.seed)
        if (products, periods, controlled.pressure, controlled.replicate) in used:
            raise ValueError("This request already started. Select the next plan row.")
        metadata = {
            "design": {"version": VERSION, **asdict(controlled)},
            "prompt_sha256": sha256(prompt.encode()).hexdigest(),
            "system_sha256": sha256(GENERATION_SYSTEM_PROMPT.encode()).hexdigest(),
            "outcome": "started_only",
        }
    temperature = 0.6
    with operation(
        "generation",
        model=model,
        temperature=temperature,
        max_tokens=GENERATION_MAX_TOKENS,
        configured_reasoning=reasoning_effort,
        num_products=products,
        num_periods=periods,
        user_prompt=prompt,
        **metadata,
    ) as event:
        if controlled:
            event["outcome"] = "other_error"
        output_path = next_original()
        event["filename"] = output_path.name
        event["phase"] = "request"
        try:
            output, elapsed = request_instance_json(
                GENERATION_SYSTEM_PROMPT,
                prompt,
                temperature=temperature,
                max_tokens=GENERATION_MAX_TOKENS,
                model=model,
                reasoning_effort=reasoning_effort,
                event=event,
                max_retries=0,
            )
        except (KeyboardInterrupt, SystemExit, InterruptedError):
            if controlled:
                event["outcome"] = "interrupted"
            raise
        except Exception as error:
            if controlled:
                event["outcome"] = (
                    "other_error"
                    if isinstance(error, (ValueError, TypeError))
                    else "transport_error"
                )
            raise
        event.update(phase="validation", llm_seconds=elapsed)

        if event.get("finish_reason") == "length":
            if controlled:
                event["outcome"] = "truncated"
            raise ValueError("Generation reached the token limit. No instance saved.")

        try:
            if controlled:
                event["outcome"] = "invalid_json"
            instance = parse_instance_json(output)
            if controlled:
                event["outcome"] = "validation_error"
                if isinstance(instance, dict):
                    event["response_size"] = [
                        instance.get("num_products"),
                        instance.get("num_periods"),
                    ]
            validate_instance(instance, benchmark=True, dimensions=(products, periods))
        except (ValueError, TypeError) as error:
            raise ValueError(f"Invalid generated instance: {error}") from None

        print(json.dumps(instance, indent=2))
        utilisation = production_workload(instance) / sum(instance["capacity"])

        if controlled:
            event["outcome"] = "save_error"
            event["metrics"] = measure(
                instance, products=products, periods=periods, pressure=controlled.pressure
            )
        event["phase"] = "save"
        paths.save_candidate(output_path, instance)
        event["result"] = record_candidate(
            output_path,
            instance,
            llm_model=event.get("response_model") or model,
            llm_seconds=elapsed,
            reasoning_effort=event.get("reasoning_effort"),
        )

        if controlled:
            event["outcome"] = "saved"
        print(f"\nInstance saved: {output_path}")
        print(f"Generation model: {event['result']['llm_model']}")
        print(f"Target nominal utilisation: {TARGET_UTILISATION:.0%}")
        print(f"Generated nominal utilisation: {utilisation:.2%}")
        print(f"Deviation: {abs(utilisation - TARGET_UTILISATION) * 100:.2f} percentage points")
        print("Mathematical feasibility: not yet tested")
        print(f"Generation time: {elapsed:.2f} seconds")
        return output_path


def main():
    try:
        generate_instance()
    except (ValueError, FileExistsError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
