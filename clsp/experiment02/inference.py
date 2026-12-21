"""Single-attempt loopback transport. Only final-channel content crosses into durable storage."""

import json
from http.client import HTTPConnection

from .design import CLIENT, MODEL, check, js


def listener():
    from .environment import listener as probe

    return probe()


def final(s):
    if s is None:
        return None
    check(isinstance(s, str), "malformed_envelope")
    marker = "<|channel|>final<|message|>"
    if s.lstrip().startswith(("<|channel|>", "<|start|>assistant")):
        if s.count(marker) != 1:
            return None
        s = s.partition(marker)[2].removesuffix("<|return|>").removesuffix("<|end|>")
    if "</think>" in s:
        s = s.rsplit("</think>", 1)[1].lstrip()
    if any(
        token in s.lower()
        for token in ("<|channel|>", "<think", "<|start|>", "<analysis>", "<reasoning>")
    ):
        return None
    s.encode()
    return s


def decode_reply(payload, model=MODEL):
    try:
        if payload["model"] != model:
            return dict(failure="configuration_mismatch")
        (choice,) = payload["choices"]
        msg = choice["message"]
        reason = choice["finish_reason"]
        check(
            msg["role"] == "assistant"
            and not msg.get("tool_calls")
            and isinstance(reason, str),
            "bad choice",
        )
        usage = payload.get("usage") or {}

        def count(container, key):
            v = container.get(key)
            return v if type(v) is int and v >= 0 else None

        return dict(
            text=final(msg["content"]),
            finish=reason if reason in ("length", "stop") else "unexpected",
            model=model,
            prompt=count(usage, "prompt_tokens"),
            completion=count(usage, "completion_tokens"),
            total=count(usage, "total_tokens"),
            reasoning=count(
                usage.get("completion_tokens_details") or {}, "reasoning_tokens"
            ),
            cached=count(usage.get("prompt_tokens_details") or {}, "cached_tokens"),
        )
    except (TypeError, KeyError, ValueError, AttributeError):
        return dict(failure="malformed_envelope")


class Local:
    def __init__(self, pid):
        self.pid = pid

    def __call__(self, body):
        conn = HTTPConnection("127.0.0.1", 8080, timeout=CLIENT["timeout_s"])
        try:
            conn.connect()
            check(listener() == [f"p{self.pid}", "n127.0.0.1:8080"], "server changed")
            conn.request(
                "POST",
                "/v1/chat/completions",
                body=js(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            r = conn.getresponse()
            if r.status != 200:
                return dict(failure="transport_failure", http=r.status)
            return decode_reply(json.loads(r.read(4 * 1024 * 1024)))
        except TimeoutError:
            return dict(failure="timeout")
        except (ValueError, RecursionError):
            return dict(failure="malformed_envelope")
        except Exception:
            return dict(failure="transport_failure")
        finally:
            conn.close()


def telemetry(r, estimate, seconds, tok, budget=8192):
    p, c, t = (r.get(k) for k in ("prompt", "completion", "total"))
    return dict(
        end_to_end_tps=c / seconds if seconds and c is not None else None,
        final_tokens=len(tok.encode(r["text"], add_special_tokens=False))
        if tok and r.get("text") is not None
        else None,
        completion_remaining=budget - c if c is not None else None,
        ttft=None,
        decode_tps=None,
        queue_s=None,
        unavailable="non-streaming; no separate server queue clock",
        discrepancy=bool(
            (p is not None and p != estimate)
            or (c is not None and c > budget)
            or r.get("cached")
            or (None not in (p, c, t) and t != p + c)
        ),
    )
