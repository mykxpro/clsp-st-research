"""Explicit local-only launcher for one cached Studio MLX snapshot.

Run manually with a registry ID and port. Reject alternate weights and adapters,
disable shared prompt caching and attest the actual loaded snapshot to Studio.
Importing this module never starts a server or loads weights.
"""

import argparse
import os
import signal
import socket
import threading

from clsp.experiment02.design import atomic, check

from .models import DECODE_MODE, MODELS, attestation, profile, snapshot, snapshot_hash


def provider(server, p, process):
    folder = snapshot(p)
    config = argparse.Namespace(
        model=str(folder),
        adapter_path=None,
        draft_model=None,
        num_draft_tokens=3,
        trust_remote_code=False,
        chat_template="",
        use_default_chat_template=False,
        chat_template_args={},
        temp=0.0,
        top_p=1.0,
        top_k=0,
        min_p=0.0,
        max_tokens=512,
        decode_concurrency=1,
        prompt_concurrency=1,
        prefill_step_size=2048,
        prompt_cache_size=0,
        prompt_cache_bytes=None,
        kv_bits=None,
        kv_group_size=64,
        quantized_kv_start=0,
        pipeline=False,
        allowed_origins=[],
    )

    class Pinned(server.ModelProvider):
        def load(self, model_path, adapter_path=None, draft_model_path=None):
            check(
                model_path in ("default_model", p["model"])
                and not adapter_path
                and draft_model_path in ("default_model", None),
                "Different model or adapter refused",
            )
            loaded = super().load(model_path, adapter_path, draft_model_path)
            # MLX-LM 0.32.2 recomputes this flag when it loads weights. With
            # concurrency 1 it still uses BatchGenerator for unseeded requests,
            # retaining Qwen padding updates through long decodes (mlx-lm #1845).
            # Use its native single-request path without changing the sampler.
            self.is_batchable = False
            return loaded

        def load_default(self):
            super().load_default()
            check(self.is_batchable is False, "MLX single-request dispatch unavailable")
            atomic(
                attestation(p["port"]),
                dict(
                    pid=process.pid,
                    born=process.create_time(),
                    revision=p["revision"],
                    model=p["model"],
                    decode_mode=DECODE_MODE,
                    weights=snapshot_hash(p),
                ),
            )

    obj = Pinned(config)
    obj._model_map[p["model"]] = str(folder)
    return obj


def check_port(port):
    """Fail before importing MLX or writing a receipt when a listener already exists."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        # Match ThreadingHTTPServer so a recent health check in TIME_WAIT
        # does not block a restart. A live listener still owns the port.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
            probe.listen(1)
        except OSError as exc:
            raise ValueError(
                f"Local port {port} unavailable. Check your existing server or select a different port."
            ) from exc


def watch_launcher():
    """Only the launcher owns the write end, even if its terminal vanishes."""
    if not os.read(0, 1):
        os.kill(os.getpid(), signal.SIGTERM)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--managed", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.managed:
        threading.Thread(target=watch_launcher, daemon=True).start()
    check(1024 <= args.port <= 65535, "Invalid port")
    try:
        check_port(args.port)
    except ValueError as exc:
        parser.error(str(exc))
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.umask(0o077)
    import psutil
    from mlx_lm import server

    p = profile(args.model, False)
    check(p["revision"] and p["context"], "Download the complete snapshot before launch")
    p["port"] = args.port
    server.run("127.0.0.1", args.port, provider(server, p, psutil.Process()))


if __name__ == "__main__":
    main()
