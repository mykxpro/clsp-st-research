"""Shared MLX client, token accounting and final-answer extraction."""

import json
import time

LLM_BASE_URL = "http://127.0.0.1:8080/v1"
LLM_MODEL = "mlx-community/gpt-oss-20b-MXFP4-Q4"
# GPT-OSS supports low, medium and high. None leaves the template default in place.
GENERATION_REASONING = "low"
REPAIR_REASONING = "high"
GENERATION_MAX_TOKENS = 8192
REPAIR_MAX_TOKENS = 24576

# Only list templates that support switching. Some Qwen variants have a fixed mode.
THINKING_MODELS = ("mlx-community/Qwen3-8B-4bit", "mlx-community/Qwen3.6-35B-A3B-4bit")
GPT_EFFORTS = ("low", "medium", "high")


def reasoning_options(model):
    """Return supported explicit choices. None always leaves the template in control."""
    if "gpt-oss" in model.lower():
        return GPT_EFFORTS
    if model in THINKING_MODELS:
        return ("on", "off")
    return ()


def response_usage(response):
    """Collect server counts and reasoning evidence without storing model text."""
    usage = getattr(response, "usage", None)
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    total = getattr(usage, "total_tokens", None)
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion

    details = getattr(usage, "completion_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", None)
    message = response.choices[0].message
    content = message.content or ""
    # MLX may return GPT-OSS analysis inline, even when the answer is truncated.
    analysis = content.partition("<|channel|>analysis<|message|>")[2].partition("<|end|>")[0]
    thinking = content.partition("<think>")[2].partition("</think>")[0]
    detected = any(
        isinstance(part, str) and part.strip()
        for part in (
            analysis,
            thinking,
            getattr(message, "reasoning", None),
            getattr(message, "reasoning_content", None),
        )
    )
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
        "reasoning_tokens": reasoning,
        "reasoning_detected": detected or (reasoning > 0 if reasoning is not None else None),
    }


def print_usage(stats, max_tokens, finish_reason):
    """Distinguish a missing breakdown from a reported count of zero."""

    def count(value):
        return f"{value:,}" if value is not None else "unavailable"

    print(
        f"Tokens: {count(stats['prompt_tokens'])} prompt | "
        f"{count(stats['completion_tokens'])} completion (limit {max_tokens:,}) | "
        f"{count(stats['total_tokens'])} total"
    )
    reasoning = stats["reasoning_tokens"]
    if reasoning is not None:
        status = f"{reasoning:,} tokens reported"
    elif stats["reasoning_detected"]:
        status = "detected (separate count unavailable)"
    else:
        status = "unknown"
    print(f"Reasoning: {status} | Finish: {finish_reason or 'unknown'}")


def request_instance_json(
    system_prompt,
    user_prompt,
    *,
    temperature,
    max_tokens=GENERATION_MAX_TOKENS,
    model=LLM_MODEL,
    reasoning_effort=None,
    event=None,
    max_retries=None,
):
    """Return the local model's raw response and the request duration."""
    from openai import OpenAI

    options = reasoning_options(model)
    # Notebook calls can inherit the GPT-OSS defaults even after a model switch.
    if options != GPT_EFFORTS and reasoning_effort in GPT_EFFORTS:
        reasoning_effort = None
    if reasoning_effort is not None and reasoning_effort not in options:
        raise ValueError(f"Unsupported reasoning effort for {model}: {reasoning_effort}")
    if event is not None:
        event["reasoning_effort"] = reasoning_effort
    extra_body = None
    if reasoning_effort is not None:
        if model in THINKING_MODELS:
            template = {"enable_thinking": reasoning_effort == "on"}
        else:
            template = {"reasoning_effort": reasoning_effort}
        extra_body = {"chat_template_kwargs": template}
        print(f"Requested reasoning setting: {reasoning_effort}")

    # Generation disables SDK retries. Other callers retain the SDK default.
    options = {} if max_retries is None else {"max_retries": max_retries}
    with OpenAI(base_url=LLM_BASE_URL, api_key="local", **options) as client:
        start = time.perf_counter()
        if event is not None and "request_id" in event:
            event["sent_settings"] = {
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "extra_body": extra_body,
                **options,
            }
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
            extra_body=extra_body,
        )
        elapsed = time.perf_counter() - start
    if not response.choices:
        raise ValueError("The model returned no choices.")
    choice = response.choices[0]
    # Report usage before validation so failed attempts are counted too.
    stats = response_usage(response)
    finish_reason = getattr(choice, "finish_reason", None)
    if event is not None:
        event["response_model"] = getattr(response, "model", None)
        if "request_id" in event:
            event["response_id"] = getattr(response, "id", None)
        event.update(stats, finish_reason=finish_reason)
    print_usage(stats, max_tokens, finish_reason)
    return choice.message.content, elapsed


def parse_instance_json(output, *, strict=False):
    """Parse plain JSON or the final answer of an MLX GPT-OSS response."""
    if not isinstance(output, str) or not output.strip():
        raise ValueError("The model returned no final answer.")

    text = output.strip()
    # MLX can include multiple Harmony channels in message.content. Only the
    # final channel is a candidate, even if an earlier channel contains JSON.
    if text.startswith(("<|channel|>", "<|start|>assistant")):
        _, marker, text = text.rpartition("<|channel|>final<|message|>")
        if not marker or not text.strip():
            raise ValueError("GPT-OSS returned no final answer. Check the token limit.")
        text = text.strip().removesuffix("<|return|>").removesuffix("<|end|>").strip()

    # Some Qwen servers return a reasoning block before the JSON.
    if text.startswith("<think>"):
        _, end, text = text.partition("</think>")
        if not end or not text.strip():
            raise ValueError("The model returned no final answer after reasoning.")
    if strict:
        def unique(pairs):
            obj = dict(pairs)
            if len(obj) != len(pairs):
                raise ValueError("Duplicate JSON key")
            return obj

        def reject_nonfinite(value):
            raise ValueError(f"Invalid JSON number {value}")

        return json.loads(text, object_pairs_hook=unique, parse_constant=reject_nonfinite)
    return json.loads(text)
