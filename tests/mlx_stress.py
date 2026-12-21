"""Opt-in local Qwen hardware check. Does not read or write any study records."""

import argparse
import json
import time

from clsp.experiment02.design import ROOT, check
from clsp.experiment02.environment import Monitor
from clsp.studio import models
from clsp.studio.runs import exclusive


def run(tokens):
    with exclusive(ROOT):
        profile = models.profile(models.QWEN)
        client = models.Transport(profile, research=True)
        check(profile.get("decode_mode") == models.DECODE_MODE, "Restart the Studio launcher")
        # A seed would itself bypass the batched path in MLX-LM 0.32.2.
        # Force a harmless repeated token so an early EOS cannot hide a regression.
        token = client.tok.encode("x", add_special_tokens=False)
        check(len(token) == 1, "Expected a single filler token")
        body = models.sampling(
            models.QWEN, dict(tokens=tokens, temperature=0.3, reasoning="on")
        )
        body.update(
            messages=[dict(role="user", content="Synthetic server load check. Repeat x.")],
            logit_bias={str(token[0]): 1000},
        )
        print(f"Testing {tokens:,} unseeded tokens on PID {client.pid}", flush=True)
        with Monitor(client.pid) as monitor:
            start = time.monotonic()
            reply = client(body)
            seconds = time.monotonic() - start
        client.verify()
        check(
            reply.get("finish") == "length" and reply.get("completion") == tokens,
            f"Full length check failed ({reply.get('failure') or reply.get('finish')})",
        )
        # A healthy worker should also handle an ordinary, unbiased request afterwards.
        follow = models.sampling(models.QWEN, dict(tokens=64, temperature=0, reasoning="off"))
        follow["messages"] = [dict(role="user", content="Reply with just the word OK.")]
        result = client(follow)
        client.verify()
        check(
            result.get("finish") == "stop" and (result.get("text") or "").strip(),
            "Missing follow-up response",
        )
        return dict(
            deployment=models.identity(profile),
            server_pid=client.pid,
            tokens=reply["completion"],
            seconds=round(seconds, 3),
            peak_sampled_rss_bytes=monitor.summary()["peak"]["server"],
            follow_up="passed",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="Send two local requests")
    parser.add_argument("--tokens", type=int, default=24576)
    args = parser.parse_args()
    print(json.dumps(run(args.tokens), indent=2))
