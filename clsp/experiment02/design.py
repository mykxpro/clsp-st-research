"""Scientific constants and byte-preserving v3 rendering. No service imports."""

import hashlib
import json
import os
import random
import re
import secrets
from decimal import Decimal
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUNS = ROOT / "runs/experiment-02"
REPORTS = ROOT / "reports/experiment-02"
PROTOCOL = "5ef100670e59887eda69cf3d139042beea48e6d6ce7935840c109717583c2cda"
MODEL = "mlx-community/gpt-oss-20b-MXFP4-Q4"
REV = "f356f2747216d7e98fee755df25987459fc19089"
SNAP = (
    Path.home()
    / ".cache/huggingface/hub/models--mlx-community--gpt-oss-20b-MXFP4-Q4/snapshots"
    / REV
)
ENDPOINT = "http://127.0.0.1:8080/v1/chat/completions"
CLIENT = dict(timeout_s=1200, max_retries=0, stream=False, endpoint=ENDPOINT)
SAMPLING = dict(
    model=MODEL,
    temperature=0.6,
    max_tokens=8192,
    chat_template_kwargs={"reasoning_effort": "low"},
)
POLICY = dict(
    permutations=99999,
    bootstrap=10000,
    matching=1000,
    alpha=0.05,
    quantile="linear",
    family="Holm H1-H3 two-sided",
)
FIRST = dict(
    OutputFlag=0,
    Threads=1,
    Seed=17,
    TimeLimit=6,
    WorkLimit=1.5,
    MIPFocus=1,
    DualReductions=0,
    MIPGap=0,
    MIPGapAbs=0,
    IntFeasTol=1e-8,
    FeasibilityTol=1e-8,
)
SECOND = dict(FIRST, TimeLimit=35, WorkLimit=12, Heuristics=0.65)
KEYS = "num_products num_periods demand capacity production_time setup_time setup_cost holding_cost initial_inventory".split()
PILOT = "X11217 X12428 X11129 X22427 X21118 X22219 X31117 X32218 X32429".split()
GRID = ["X" + "".join(p) for p in product("123", "12", "124", "12", "789")]
STREAMS = "fixtures pilot_order formal_reference formal_order sampling H1 H2 H3 bootstrap matching".split()
TIMES = {11: [5, 8, 11, 14, 17], 43: [21, 32, 43, 54, 65]}
COSTS = {
    1: [25, 37, 50, 62, 75],
    2: [100, 150, 200, 250, 300],
    4: [400, 600, 800, 1000, 1200],
}
HOLD = [Decimal(k) for k in ("0.8", "0.9", "1", "1.1", "1.2")]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def filehash(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def js(x):
    return json.dumps(
        x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(x):
    return sha(js(x))


def atomic(path, obj, raw=False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name("." + path.name + "." + secrets.token_hex(6))
    with tmp.open("xb") as f:
        os.chmod(tmp, 0o600)
        f.write(obj if raw else (js(obj) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read(p):
    return json.loads(p.read_bytes())


def literal():
    b = (HERE / "protocol.md").read_bytes()
    check(len(b) == 25078 and sha(b) == PROTOCOL, "Protocol digest mismatch")
    blocks = re.findall(
        r"^~~~text\n(.*?)\n~~~$".replace("~~~", chr(96) * 3), b.decode(), re.M | re.S
    )
    blocks.append("\n" + blocks[0] + "\n")
    check(
        [sha(x) for x in blocks] == (HERE / "blocks.sha256").read_text().split(),
        "Prompt mismatch",
    )
    return blocks


BODY, COMMON, FINAL, EXAMPLE, ORIGINALITY, LOW, HIGH, SYSTEM = literal()


def factors(g):
    check(re.fullmatch(r"[XM][123][12][124][12][789]", g), "Bad configuration")
    n, t, s, p = (
        10 * int(g[1]),
        int(g[3]),
        11 if g[4] == "1" else 43,
        10 * int(g[5]) + 5,
    )
    return dict(
        n=n,
        tbo=t,
        s=s,
        target=p,
        variability="low" if g[2] == "1" else "high",
        capacity=90 * n * (100 * t + s) // (t * p),
    )


def number(v):
    d = Decimal(str(v))
    if d == d.to_integral():
        return str(int(d))
    return format(d, "f").rstrip("0").rstrip(".")


def numeric(v):
    if isinstance(v, list):
        return "[" + ",".join(map(numeric, v)) + "]"
    return number(v)


def instance(a):
    return "{" + ",".join(js(k) + ":" + numeric(a[k]) for k in KEYS) + "}"


def messages(g, arm, ref=None):
    f = factors(g)
    low = f["variability"] == "low"
    t = f["tbo"]
    params = dict(
        N=f["n"],
        CAP=f["capacity"],
        VAR=f["variability"],
        DEMAND_RULE=LOW if low else HIGH,
        TIMES=js(TIMES[f["s"]]),
        COSTS=js(COSTS[t]),
        PCT=f["target"],
        TBO=t,
        UNIT="period" if t == 1 else "periods",
    )
    blocks = [COMMON.format(**params)]
    check(arm in ("A", "B", "C"), "Unknown arm")
    if arm != "A":
        blocks.append(EXAMPLE.format(REFERENCE_JSON=instance(ref)))
    if arm == "C":
        blocks.append(ORIGINALITY)
    blocks.append(FINAL.format(**params))
    return [
        dict(role="system", content=SYSTEM),
        dict(role="user", content="\n\n".join(blocks)),
    ]


def seeds(master):
    return {k: int(sha(f"e02.v3/{master}/{k}")[:16], 16) for k in STREAMS}


def labels(groups, seed):
    rng = random.Random(seed)
    return {g: rng.randrange(5) for g in sorted(groups)}


def schedule(mode, groups, streams):
    pilot = mode == "pilot"
    check(mode in ("pilot", "formal", "mock"), "Unknown mode")
    check(
        set(groups)
        == set(
            PILOT
            if pilot
            else (GRID if mode == "formal" else ["M" + g[1:] for g in GRID])
        ),
        "Wrong frame",
    )
    rng = random.Random(streams["pilot_order" if pilot else "formal_order"])
    samples = random.Random(streams["sampling"])
    slots = []
    for wave in [1, 2] if pilot else [0]:
        blocks = [
            (g, r) for g in sorted(groups) for r in ([wave] if pilot else range(1, 8))
        ]
        rng.shuffle(blocks)
        for g, r in blocks:
            for a in rng.sample("ABC", 3):
                slot = f"{mode}-{g}-{r}-{a}"
                slots.append(
                    dict(
                        slot=slot,
                        block=f"{g}-{r}",
                        wave=wave,
                        g=g,
                        round=r,
                        arm=a,
                        pilot_id=f"P{PILOT.index(g) + 1:02}" if pilot else None,
                        order=len(slots) + 1,
                        seed=samples.getrandbits(31),
                        **factors(g),
                    )
                )
    return slots
