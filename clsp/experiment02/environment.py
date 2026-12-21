"""Offline provenance and resource telemetry. Never load model weights for preflight."""

import os
import platform
import shutil
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from importlib.metadata import distribution, version
from pathlib import Path

import psutil

from .design import (
    CLIENT,
    EXAMPLE,
    FIRST,
    HERE,
    MODEL,
    ORIGINALITY,
    POLICY,
    PROTOCOL,
    REPORTS,
    REV,
    ROOT,
    RUNS,
    SAMPLING,
    SECOND,
    SNAP,
    atomic,
    check,
    digest,
    filehash,
    instance,
    messages,
    read,
    sha,
)
from .fixtures import fixtures
from .forecast import scenarios
from .frame import load
from .solver import recheck, solve

CAP = 16384
SERVER = "8d475058966cf90afcf8cb857f218c2b9dbc01ad1c506d9726de655a90d80723"
SNAPSHOT = "2bf4ae52b5ef40ea6590ec7f88c24fdab3845edaa58c6ed6862d3f151607c4ba"
ATTEST = RUNS / "local-server.json"
SERVING = dict(
    top_p=1.0,
    top_k=0,
    min_p=0.0,
    penalties=0,
    xtc_probability=0,
    prompt_cache_size=0,
    decode_concurrency=1,
    prompt_concurrency=1,
    prefill_step_size=2048,
    seed=True,
    context=CAP,
    server_sha=SERVER,
    kv_bits=None,
    templates="snapshot",
    truncation=False,
)


def utc():
    return datetime.now(timezone.utc).isoformat()


def command(*args):
    return subprocess.check_output(args, cwd=ROOT).decode().strip()


def code():
    status = command("git", "status", "--porcelain=v1", "-uall")
    changed = command("git", "diff", "--binary", "HEAD")
    extra = {
        p[3:]: filehash(ROOT / p[3:])
        for p in status.splitlines()
        if p.startswith("?? ") and (ROOT / p[3:]).is_file()
    }
    return dict(
        revision=command("git", "rev-parse", "HEAD"),
        branch=command("git", "branch", "--show-current"),
        dirty=digest([status, changed, extra]),
        sources=digest(
            {
                str(p.relative_to(ROOT)): filehash(p)
                for p in [
                    *HERE.glob("*.py"),
                    *HERE.glob("*.md"),
                    HERE / "blocks.sha256",
                    ROOT / "clsp/solver.py",
                    *ROOT.glob("audits/trigeiro/*.py"),
                ]
            }
        ),
    )


def machine():
    return dict(
        os=platform.platform(),
        cpu=command("sysctl", "-n", "machdep.cpu.brand_string")
        if sys.platform == "darwin"
        else platform.machine(),
        cores=os.cpu_count(),
        memory_bytes=psutil.virtual_memory().total,
        python=sys.version,
        packages={
            k: version(k)
            for k in "numpy gurobipy mlx mlx-lm transformers huggingface-hub tokenizers psutil jinja2 openai".split()
        },
    )


def server_file():
    return Path(distribution("mlx-lm").locate_file("mlx_lm/server.py"))


def snapshot():
    h = {p.name: filehash(p) for p in SNAP.iterdir()}
    check(
        digest(h) == SNAPSHOT and filehash(server_file()) == SERVER,
        "MLX snapshot or server differs",
    )
    config = read(SNAP / "tokenizer_config.json")
    return dict(
        model=MODEL,
        revision=REV,
        path="snapshots/" + REV,
        files=h,
        template=sha(config["chat_template"]),
        declared=read(SNAP / "config.json")["max_position_embeddings"],
    )


def tokenizer():
    os.environ["HF_HUB_OFFLINE"] = "1"
    from mlx_lm.tokenizer_utils import load as load_tokenizer

    return load_tokenizer(SNAP, tokenizer_config_extra={"local_files_only": True})


def tokens(tok, msg):
    args = dict(tools=None, add_generation_prompt=True, reasoning_effort="low")
    text = tok.apply_chat_template(msg, tokenize=False, **args)
    check(
        "Reasoning: low" in text and text.endswith("<|start|>assistant"),
        "wrong template",
    )
    ids = tok.apply_chat_template(msg, tokenize=True, **args)
    check(len(ids) + 8192 <= CAP, "context overflow")
    return ids


def runtime():
    return digest([machine(), code(), SERVING, SNAPSHOT])


def listener():
    p = subprocess.run(
        ["/usr/sbin/lsof", "-nP", "-a", "-iTCP:8080", "-sTCP:LISTEN", "-Fpn"],
        check=False,
        capture_output=True,
        text=True,
    )
    check(p.returncode in (0, 1) and not p.stderr, "listener inspection failed")
    return [line for line in p.stdout.splitlines() if line.startswith(("p", "n"))]


def observed_process():
    """Only collect non-identifying command flags. A CLI model ID is never attestation."""
    observed = listener()
    if len(observed) != 2 or not observed[0].startswith("p"):
        return None
    try:
        proc = psutil.Process(int(observed[0][1:]))
        args = proc.cmdline()
        return dict(
            loopback=observed[1] == "n127.0.0.1:8080",
            mlx=any("mlx_lm" in a for a in args),
            id_matches=MODEL in args,
            rss=proc.memory_info().rss,
            cache_flag="--prompt-cache-size" in args,
        )
    except (ValueError, psutil.Error):
        return None


def verified_server():
    a = read(ATTEST)
    pid = a["pid"]
    proc = psutil.Process(pid)
    check(
        a["runtime"] == runtime()
        and proc.create_time() == a["born"]
        and "clsp.experiment02.serve" in proc.cmdline()
        and listener() == [f"p{pid}", "n127.0.0.1:8080"],
        "unverified server",
    )
    return pid


def sample(pid=None):
    vm = psutil.virtual_memory()

    def rss(p):
        try:
            return psutil.Process(p).memory_info().rss
        except psutil.Error:
            return None

    return dict(
        utc=utc(),
        client=rss(os.getpid()),
        server=rss(pid) if pid else None,
        available=vm.available,
        pressure_proxy_pct=vm.percent,
        swap=psutil.swap_memory().used,
        cpu_pct=psutil.cpu_percent(),
        free=shutil.disk_usage(ROOT).free,
    )


class Monitor:
    def __init__(self, pid=None):
        self.pid = pid
        self.stop = threading.Event()
        self.data = []

    def _watch(self):
        while not self.stop.wait(1):
            self.data.append(sample(self.pid))

    def __enter__(self):
        self.data.append(sample(self.pid))
        self.worker = threading.Thread(target=self._watch, daemon=True)
        self.worker.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.worker.join()
        self.data.append(sample(self.pid))

    def summary(self):
        a, b = self.data[0], self.data[-1]
        return dict(
            samples=self.data,
            peak={
                k: max((r[k] for r in self.data if r[k] is not None), default=None)
                for k in ("client", "server", "cpu_pct", "pressure_proxy_pct", "swap")
            },
            min_available=min(r["available"] for r in self.data),
            swap_delta=b["swap"] - a["swap"],
            disk_delta=a["free"] - b["free"],
            mlx_active=None,
            mlx_peak=None,
            thermal=None,
            unknown="No cross-process Metal/thermal API. Pressure is host used %, not kernel pressure.",
        )


def inspect():
    state = "unverified"
    try:
        pid = verified_server()
        state = "pinned"
    except (OSError, ValueError, psutil.Error):
        pid = None
    return dict(
        machine=machine(),
        code=code(),
        snapshot=snapshot(),
        server=state,
        effective=CAP if pid else None,
        resources=sample(pid),
        listener_detected=bool(listener()),
        observed_process=observed_process(),
        server_pid=pid,
    )


def envelope(tok, frame):
    from numpy import percentile

    bins = {}
    hashes = set()
    for g, cases in frame.items():

        def count(arm, a, g=g):
            msg = messages(g, arm, a)
            body = msg[1]["content"]
            check(
                g not in body and body == body.strip() and "{CAP}" not in body, "leak"
            )
            hashes.add(digest(msg))
            bins.setdefault(arm + str(a["num_products"]), []).append(
                len(tokens(tok, msg))
            )
            return body

        direct = count("A", cases[0])
        for a in cases:
            b = count("B", a)
            c = count("C", a)
            check(
                c.replace(ORIGINALITY + "\n\n", "") == b
                and b.replace(EXAMPLE.format(REFERENCE_JSON=instance(a)) + "\n\n", "")
                == direct,
                "prompt drift",
            )
    check(len(hashes) == sum(len(v) for v in bins.values()), "unexpected duplicate")
    return {
        k: dict(
            n=len(v),
            minimum=min(v),
            median=statistics.median(v),
            p95=float(percentile(v, 95)),
            maximum=max(v),
            proposed_headroom=CAP - max(v) - 8192,
        )
        for k, v in sorted(bins.items())
    }


def verify_renderer(tok, eng):
    """Call only the installed message renderer, with no server, weights, generation or requests."""
    from types import SimpleNamespace

    from mlx_lm.server import CompletionRequest, ResponseGenerator

    stub = SimpleNamespace(
        model_provider=SimpleNamespace(
            processor=None, cli_args=SimpleNamespace(chat_template_args={})
        )
    )
    args = SimpleNamespace(chat_template_kwargs=SAMPLING["chat_template_kwargs"])
    for g, group in eng.items():
        for arm in "ABC":
            msg = messages(g, arm, group[0])
            before = digest(msg)
            req = CompletionRequest("chat", "", msg, None, None)
            actual = ResponseGenerator._tokenize(stub, tok, req, args)[0]
            check(
                before == digest(msg) and actual == tokens(tok, msg),
                "MLX template mismatch",
            )
    return 3 * len(eng)


def preflight():
    info = inspect()
    history, checks = load()
    eng, proof = fixtures(history)
    tok = tokenizer()
    start = time.monotonic()
    for _ in range(50):
        sample()
    overhead = (time.monotonic() - start) / 50
    a = eng["X31117"][0]
    with Monitor() as mon:
        s = solve(a, 1)
        recheck(a, s)
        check(
            s["status"] in ("optimal", "feasible_unproven", "unresolved"),
            "licence/solver",
        )
    for k in ("plan", "check"):
        s.pop(k, None)
    report = dict(
        **info,
        renderer_fixture_checks=verify_renderer(tok, eng),
        at=utc(),
        protocol=PROTOCOL,
        history=checks,
        server_policy=SERVING,
        client=CLIENT,
        sampling=SAMPLING,
        stages=[FIRST, SECOND],
        analysis=POLICY,
        monitor_sample_s=overhead,
        monitor=mon.summary(),
        largest=s,
        fixture_checks={
            g: {
                k: v
                for k, v in p.items()
                if k not in ("plan", "instance", "verification")
            }
            for g, p in proof.items()
        },
        possible=envelope(tok, history),
        engineering=envelope(tok, eng),
    )
    check(
        sum(v["n"] for v in report["possible"].values()) == 1188
        and sum(v["n"] for v in report["engineering"].values()) == 27,
        "coverage",
    )
    report["live_headroom"] = (
        CAP
        - 8192
        - max(
            v["maximum"]
            for k in ("possible", "engineering")
            for v in report[k].values()
        )
        if info["effective"]
        else None
    )
    report["context_verified"] = info["effective"] is not None
    report["scenarios"] = scenarios()
    atomic(
        REPORTS
        / ("deployment.json" if info["effective"] else "phase-I/preflight.json"),
        report,
    )
    return report
