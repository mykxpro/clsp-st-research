"""Dedicated loopback MLX launcher. Never imported by tests or preflight."""

import argparse
import os
import sys

from .design import MODEL, SNAP, atomic, check
from .environment import ATTEST, listener, runtime, snapshot, tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--serve-local", action="store_true", required=True)
    parser.parse_args()
    check(not listener(), "Port occupied")
    os.environ["HF_HUB_OFFLINE"] = "1"
    snapshot()
    os.umask(0o077)
    import psutil
    from mlx_lm import server

    old_tokenize = server.ResponseGenerator._tokenize

    class Provider(server.ModelProvider):
        def __init__(self, args):
            super().__init__(args)
            self._model_map[MODEL] = str(SNAP)

        def load_default(self):
            super().load_default()
            atomic(
                ATTEST,
                dict(
                    pid=os.getpid(),
                    born=psutil.Process().create_time(),
                    runtime=runtime(),
                ),
            )

        def load(self, model_path, adapter_path=None, draft_model_path=None):
            check(
                model_path in ("default_model", MODEL)
                and not adapter_path
                and draft_model_path in ("default_model", None),
                "wrong model",
            )
            return super().load(model_path, adapter_path, draft_model_path)

    def guarded(self, tokenizer, request, args):
        check(
            args.chat_template_kwargs == {"reasoning_effort": "low"}
            and args.seed is not None
            and args.max_tokens == 8192
            and args.sampling.temperature == 0.6
            and not request.tools
            and [m["role"] for m in request.messages] == ["system", "user"],
            "non-study request",
        )
        expected = tokens(tokenizer, request.messages)
        result = old_tokenize(self, tokenizer, request, args)
        check(result[0] == expected, "input changed")
        return result

    server.ResponseGenerator._tokenize = guarded
    server.ModelProvider = Provider
    sys.argv = [
        "mlx_lm.server",
        "--model",
        str(SNAP),
        "--host",
        "127.0.0.1",
        "--port",
        "8080",
        "--prompt-cache-size",
        "0",
        "--prompt-concurrency",
        "1",
        "--decode-concurrency",
        "1",
        "--log-level",
        "ERROR",
    ]
    server.main()


if __name__ == "__main__":
    main()
