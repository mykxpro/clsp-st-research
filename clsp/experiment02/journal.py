"""Restricted allocation, exclusive writer and transactional append-only evidence."""

import fcntl
import json
import re
import secrets
import sqlite3
from collections import defaultdict
from contextlib import contextmanager

from .design import (
    CLIENT,
    FIRST,
    POLICY,
    PROTOCOL,
    REPORTS,
    RUNS,
    SAMPLING,
    SECOND,
    atomic,
    check,
    digest,
    instance,
    js,
    labels,
    messages,
    read,
    schedule,
    seeds,
)
from .environment import SERVING, code, machine, utc
from .fixtures import FIXTURE_SEED, fixtures, synthetic
from .frame import load
from .originality import index


def path(mode, name, reports=False):
    check(
        mode in ("mock", "pilot", "formal")
        and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name)
        and name != "calibration",
        "invalid run",
    )
    root = (REPORTS if reports else RUNS) / mode / name
    check(root.resolve() == root, "unsafe path")
    return root


@contextmanager
def lock(p):
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (p / ".lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def render(slot, frame, assignment):
    g = slot["g"]
    return messages(
        g, slot["arm"], None if slot["arm"] == "A" else frame[g][assignment[g]]
    )


def layout(mode, frame, master, proof):
    streams = seeds(master)
    if mode == "pilot":
        streams["fixtures"] = FIXTURE_SEED
        assign = dict.fromkeys(frame, 0)
    else:
        assign = labels(frame, streams["formal_reference"])
    slots = schedule(mode, frame, streams)
    prompts = {s["slot"]: digest(render(s, frame, assign)) for s in slots}
    return dict(
        master=master,
        streams=streams,
        assignment=assign,
        fixtures=proof,
        slots=slots,
        order=[s["block"] for s in slots[::3]],
        prompts=prompts,
    )


def create(mode, name, pre=None, decision=None):
    root = path(mode, name)
    check(not path(mode, name, True).exists(), "report id already in use")
    if mode == "mock":
        frame = synthetic()
        proof = {}
        master = "mock-v3"
        pre = {}
    else:
        check(
            pre
            and pre["context_verified"]
            and pre["live_headroom"] >= 0
            and pre["code"] == code(),
            "requires current verified preflight",
        )
        frame, info = load()
        check(pre["history"] == info, "history mismatch")
        if mode == "pilot":
            frame, proof = fixtures(frame)
        else:
            check(
                decision and decision["pilot_reviewed"] and decision["offline"],
                "missing formal decision",
            )
            proof = {}
        master = secrets.token_hex(32)
    root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if mode == "pilot":
        (root.parent / ".v3-pilot").mkdir()
    if mode == "formal":
        # Claim the sole v3 draw before randomisation. Never redraw on an interrupted freeze.
        (root.parent / ".v3-draw").mkdir()
    root.mkdir(mode=0o700)
    atomic(root / "seed.json", master)
    allocation = layout(mode, frame, master, proof)
    manifest = dict(
        mode=mode,
        name=name,
        created=utc(),
        protocol=PROTOCOL,
        code=code(),
        machine=machine(),
        sampling=SAMPLING,
        client=CLIENT,
        solver=[FIRST, SECOND],
        analysis=POLICY,
        server=SERVING,
        preflight=pre,
        decision=decision,
        rng="SHA256 e02.v3/master/stream first 64 bits, Python MT19937, analysis NumPy PCG64",
        frame=digest({g: [instance(a) for a in group] for g, group in frame.items()}),
        allocation=digest(allocation),
        assignment=digest(allocation["assignment"]),
        planned=len(allocation["slots"]),
    )
    atomic(root / "allocation.json", allocation)
    atomic(root / "manifest.json", manifest)
    with Ledger(root, digest(manifest), True):
        pass
    atomic(root / "archive.json", dict(manifest=manifest, sha=digest(manifest)))
    return digest(manifest)


class Ledger:
    def __init__(self, root, seal, create=False):
        self.root = root
        self.seal = seal
        p = root / "events.sqlite"
        check(create != p.exists(), "missing or reused ledger")
        db = self.db = sqlite3.connect(p)
        try:
            self._initialize(root, create, self.seal)
        except BaseException:
            db.close()
            raise

    def _initialize(self, root, create, seal):
        db = self.db
        db.execute("pragma synchronous=FULL")
        db.execute("pragma fullfsync=ON")
        if root.parent.name == "mock":
            db.execute("pragma fullfsync=OFF")
            db.execute("pragma journal_mode=WAL")
            db.execute("pragma synchronous=NORMAL")
        if create:
            db.executescript("""create table log(seq integer primary key,slot text,kind text,data text,hash text);
            create table head(n integer,hash text);
            create trigger no_update before update on log begin select raise(abort,'immutable'); end;
            create trigger no_delete before delete on log begin select raise(abort,'immutable'); end;""")
            with db:
                db.execute("insert into head values (0,?)", (seal,))
        self.events = defaultdict(dict)
        self.order = []
        self.n = 0
        self.last = seal
        for seq, slot, kind, data, h in db.execute("select * from log order by seq"):
            check(
                seq == self.n + 1 and digest([self.last, seq, slot, kind, data]) == h,
                "journal corruption",
            )
            self._apply(seq, slot, kind, json.loads(data), h)
        check(
            db.execute("select * from head").fetchall() == [(self.n, self.last)],
            "stale journal",
        )

    def _apply(self, n, slot, kind, data, h):
        check(kind not in self.events[slot], "duplicate event")
        if kind == "intent":
            self.order.append(slot)
        self.events[slot][kind] = data
        self.n = n
        self.last = h

    def add(self, slot, kind, data):
        check(kind not in self.events[slot], "repeat event")
        if kind == "intent" and self.m["mode"] != "mock":
            # An independent durable tombstone prevents a rolled-back database
            # from issuing a second attempt. No network I/O precedes both writes.
            guard = self.root / "issued" / slot
            check(not guard.exists(), "dispatch marker already exists")
            atomic(guard, dict(manifest=self.seal, slot=slot, sha=data["sha"]))
        n = self.n + 1
        s = js(data)
        h = digest([self.last, n, slot, kind, s])
        with self.db:
            self.db.execute("insert into log values(?,?,?,?,?)", (n, slot, kind, s, h))
            check(
                self.db.execute(
                    "update head set n=?,hash=? where n=? and hash=?",
                    (n, h, self.n, self.last),
                ).rowcount
                == 1,
                "concurrent update",
            )
        self._apply(n, slot, kind, data, h)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()


@contextmanager
def opened(mode, name, expected=None):
    root = path(mode, name)
    check(root.is_dir(), "unknown run")
    with lock(root):
        m = read(root / "manifest.json")
        seal = digest(m)
        check(
            (not expected or seal == expected)
            and read(root / "archive.json") == dict(manifest=m, sha=seal),
            "manifest mismatch",
        )
        check(
            (m["mode"], m["name"], m["protocol"]) == (mode, name, PROTOCOL)
            and m["code"] == code()
            and m["machine"] == machine(),
            "stale or mixed mode",
        )
        check(
            m["sampling"] == SAMPLING
            and m["client"] == CLIENT
            and m["solver"] == [FIRST, SECOND]
            and m["analysis"] == POLICY
            and m["server"] == SERVING,
            "settings mismatch",
        )
        if mode == "mock":
            history = synthetic()
        else:
            history, info = load(False)
            check(
                all(m["preflight"]["history"][k] == v for k, v in info.items()),
                "changed audit",
            )
        frame, proof = fixtures(history) if mode == "pilot" else (history, {})
        a = read(root / "allocation.json")
        check(
            m["frame"]
            == digest({g: [instance(b) for b in group] for g, group in frame.items()})
            and digest(a) == m["allocation"]
            and digest(a["assignment"]) == m["assignment"]
            and a == layout(mode, frame, read(root / "seed.json"), proof),
            "allocation mismatch",
        )
        with Ledger(root, seal) as db:
            db.m = m
            db.a = a
            db.frame = frame
            db.history = index(b for group in history.values() for b in group)
            db.slots = a["slots"]
            planned = [s["slot"] for s in db.slots]
            check(
                m["planned"] == len(planned)
                and db.order == planned[: len(db.order)]
                and all("complete" in db.events[s] for s in db.order[:-1]),
                "order mismatch",
            )
            check(set(db.events) <= set(db.order) | {"gate"}, "unknown evidence")
            if mode != "mock":
                marks = {
                    p.name
                    for p in (root / "issued").glob("*")
                    if not p.name.startswith(".")
                }
                check(marks == set(db.order), "dispatch markers disagree with journal")
                for slot in db.order:
                    check(
                        read(root / "issued" / slot)
                        == dict(
                            manifest=seal,
                            slot=slot,
                            sha=db.events[slot]["intent"]["sha"],
                        ),
                        "dispatch evidence mismatch",
                    )
            yield db
