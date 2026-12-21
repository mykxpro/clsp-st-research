"""Resolve a selected profile to a local MLX process and send one final-only request.

Studio supplies settings and messages, never URLs. The research adapters additionally
bind the weights, tokenizer, process and serial serving policy before dispatch.
"""

import json
import os
import re
import subprocess
import time
from functools import lru_cache
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from clsp import llm
from clsp.experiment02.design import check, digest, filehash, read
from clsp.experiment02.inference import decode_reply

GPT = llm.LLM_MODEL
QWEN = "mlx-community/Qwen3.6-35B-A3B-4bit"
MODELS = (GPT, *llm.THINKING_MODELS)
DECODE_MODE = "single-request-v1"


class BeforeDispatch(ValueError):
    """A check failed before the study reserved a slot or issued a request."""


def check_health(port):
    """A listening HTTP process can outlive its MLX generation thread."""
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"MLX worker unavailable (HTTP {response.status}). Restart MLX.")
        if json.loads(response.read(4096)) != {"status": "ok"}:
            raise ValueError("MLX worker did not report ready. Check the server.")
    except (OSError, HTTPException, json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError("MLX health check failed. Check the server.") from exc
    finally:
        conn.close()


def attestation(port):
    return Path(__file__).resolve().parents[2] / ".studio-locks" / f"mlx-{port}.json"


def snapshot_hash(p):
    files = sorted(f for f in snapshot(p).iterdir() if f.is_file())
    check(any(f.suffix == ".safetensors" for f in files), "Missing local weights")
    return digest({f.name: filehash(f) for f in files})


def sampling(model, settings):
    check(model in MODELS and isinstance(settings, dict), "Choose a supported model and settings")
    effort = settings.get("reasoning")
    limit = settings.get("tokens")
    temp = settings.get("temperature")
    check(effort in ("default", *llm.reasoning_options(model)), "Choose compatible reasoning")
    check(type(limit) is int and 1 <= limit <= 131072, "Completion limit must be 1–131072")
    check(type(temp) in (float, int) and 0 <= temp <= 2, "Temperature must be 0–2")
    body = dict(model=model, max_tokens=limit, temperature=temp)
    if effort != "default":
        body["chat_template_kwargs"] = (
            dict(reasoning_effort=effort) if model == GPT else dict(enable_thinking=effort == "on")
        )
    return body


def port_for(model):
    check(model in MODELS, "Unknown model")
    key = ("GPT", "QWEN8", "QWEN")[MODELS.index(model)]
    port = int(os.environ.get("CLSP_" + key + "_PORT", "8080"))
    check(1024 <= port <= 65535, "Invalid local port")
    return port


def listener(port):
    """The MLX /models list includes cached weights, so it cannot attest a deployment."""
    import psutil

    out = subprocess.run(
        ["lsof", "-nP", "-iTCP:" + str(port), "-sTCP:LISTEN", "-Fpn"],
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    if not out:
        return None
    # macOS lsof may include an f<descriptor> line even with only p and n requested.
    # Keep the one-process, one-loopback-listener requirement on both output formats.
    check(
        re.fullmatch(r"p[0-9]+", out[0])
        and (len(out) == 2 or (len(out) == 3 and re.fullmatch(r"f[0-9]+", out[1])))
        and out[-1] == f"n127.0.0.1:{port}",
        "Not a dedicated IPv4 loopback server",
    )
    proc = psutil.Process(int(out[0][1:]))
    args = proc.cmdline()
    pinned = "clsp.studio.serve" in args
    check(
        (
            pinned
            or "mlx_lm.server" in args
            or any(Path(x).name == "mlx_lm.server" for x in args)
            or ("mlx_lm" in args and "server" in args)
        )
        and "--model" in args,
        "Reserved or unverified deployment",
    )
    name = args[args.index("--model") + 1]
    check(name in MODELS, "Unsupported served model")
    if pinned:
        proof = read(attestation(port))
        check(
            proof["pid"] == proc.pid
            and proof["born"] == proc.create_time()
            and proof["model"] == name,
            "Stale server receipt",
        )
    else:
        proof = {}
    check(
        not any(
            x.startswith(
                (
                    "--adapter",
                    "--draft",
                    "--chat-template",
                    "--use-default-chat-template",
                    "--trust-remote-code",
                )
            )
            for x in args
        ),
        "Unsupported serving override",
    )
    return dict(model=name, pid=proc.pid, born=proc.create_time(), serial=pinned, receipt=proof)


def profile(model, probe=True):
    port = port_for(model)
    command = f".venv/bin/python -m clsp.studio.serve --model {model} --port {port}"
    p = dict(
        model=model,
        port=port,
        options=["default", *llm.reasoning_options(model)],
        served=None,
        online=False,
        serial=False,
        revision=None,
        context=None,
        command=command,
    )
    cache = Path.home() / ".cache/huggingface/hub" / ("models--" + model.replace("/", "--"))
    try:
        rev = (cache / "refs/main").read_text().strip()
        check(re.fullmatch("[a-f0-9]{40}", rev), "Unknown revision")
        cfg = read(cache / "snapshots" / rev / "config.json")
        p.update(revision=rev, context=cfg.get("text_config", cfg).get("max_position_embeddings"))
    except (ValueError, OSError):
        pass
    if not probe:
        return p
    try:
        info = listener(port)
        if not info:
            raise ValueError("Offline")
        p.update(served=info["model"], pid=info["pid"], born=info["born"], serial=info["serial"])
        check(info["model"] == model, "Different model served")
        check_health(port)
        if info["serial"]:
            check(
                info["receipt"].get("decode_mode") == DECODE_MODE,
                "Restart MLX with the updated Studio launcher for single-request decoding.",
            )
            p["decode_mode"] = DECODE_MODE
            check(
                info["receipt"]["revision"] == p["revision"], "Cached revision changed since launch"
            )
            p["signature"] = info["receipt"]["weights"]
        check(p["context"] and p["revision"], "Local context or revision unknown")
        p["online"] = True
    except Exception as exc:
        p["error"] = str(exc) if isinstance(exc, ValueError) else "Cannot verify local MLX process"
    return p


def snapshot(p):
    return (
        Path.home()
        / ".cache/huggingface/hub"
        / ("models--" + p["model"].replace("/", "--"))
        / "snapshots"
        / p["revision"]
    )


@lru_cache(maxsize=3)
def tokenizer(folder):
    from mlx_lm.tokenizer_utils import load

    return load(folder, tokenizer_config_extra={"local_files_only": True})


def identity(p):
    return {k: p.get(k) for k in ("model", "revision", "port", "context", "serial", "decode_mode")}


class Transport:
    """Duck-typed transport for the Studio runner. It never follows redirects or retries."""

    def __init__(self, p, research=False):
        check(p["online"], p.get("error", "Offline or mismatched model"))
        check(not research or p["serial"], "Reconnect with the displayed serial MLX command")
        self.p = p
        self.pid = p["pid"]
        self.context = min(32768, p["context"]) if research else p["context"]
        self.tok = tokenizer(snapshot(p))

    def verify(self):
        p = profile(self.p["model"])
        check(p["online"], p.get("error", "MLX unavailable"))
        check(
            identity(p) == identity(self.p)
            and p["pid"] == self.pid
            and p["born"] == self.p["born"],
            "Deployment changed. Refresh.",
        )
        return self.pid

    def fingerprint(self):
        signature = snapshot_hash(self.p)
        check(signature == self.p["signature"], "Loaded weights changed since launch")
        return signature

    def tokens(self, body):
        check(body["model"] == self.p["model"], "Model mismatch")
        args = dict(tools=None, add_generation_prompt=True, **body.get("chat_template_kwargs", {}))
        ids = self.tok.apply_chat_template(body["messages"], tokenize=True, **args)
        check(
            len(ids) + body["max_tokens"] <= self.context,
            f"Prompt uses {len(ids)} tokens. Reduce completion budget to fit {self.context}.",
        )
        return ids

    def __call__(self, body):
        self.tokens(body)
        c = HTTPConnection("127.0.0.1", self.p["port"], timeout=1200)
        try:
            c.connect()
            # Recheck the process and worker on the connected port before
            # sending any prompt. Never replay a POST after a disconnect.
            try:
                self.verify()
            except ValueError:
                return dict(failure="deployment_unavailable")
            c.request(
                "POST",
                "/v1/chat/completions",
                json.dumps(body).encode(),
                {"Content-Type": "application/json"},
            )
            response = c.getresponse()
            if response.status != 200:
                return dict(failure="transport_failure", http=response.status)
            limit = 8 * 1024 * 1024
            raw = response.read(limit + 1)
            if len(raw) > limit:
                return dict(failure="oversized_response")
            payload = json.loads(raw)
            if isinstance(payload, dict) and isinstance(payload.get("model"), str):
                if payload["model"] != body["model"]:
                    return dict(failure="configuration_mismatch", model_mismatch=True)
            else:
                return dict(failure="malformed_envelope")
            result = decode_reply(payload, body["model"])
            if result.get("completion", 0) and result["completion"] > body["max_tokens"]:
                return dict(failure="configuration_mismatch")
            return result
        except TimeoutError:
            return dict(failure="timeout")
        except (OSError, HTTPException):
            try:
                check_health(self.p["port"])
            except ValueError:
                return dict(failure="worker_unavailable")
            return dict(failure="transport_failure")
        except (ValueError, RecursionError):
            return dict(failure="malformed_envelope")
        finally:
            c.close()


def text_request(data, client):
    prompt = data.get("prompt")
    check(isinstance(prompt, str) and prompt.strip(), "Enter a message")
    body = sampling(data["model"], data["generation"])
    body["messages"] = [dict(role="user", content=prompt)]
    start = time.monotonic()
    reply = client(body)
    check(
        not reply.get("failure"),
        f"MLX request failed ({reply.get('failure')}). Check the server and refresh.",
    )
    return dict(reply, seconds=time.monotonic() - start)
