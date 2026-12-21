"""Rebuild Studio's catalogue from native folders and coordinate typed run transitions.

The browser receives only allowlisted projections. Frozen metadata and the append-only
engine records stay local. A preview is stateless and cannot allocate an assignment.
"""

import csv
import fcntl
import platform
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import uuid4

from clsp.experiment02.design import ROOT, atomic, check, digest, filehash, read

from . import models
from .adapters import DESIGNS, controls, first_results, protocol

PILOT_ROOTS = {
    "p02-tech-v3": "pilot",
    "qwen16-tech-v3": "qwen16/pilot",
    "gpt16-tech-v3": "gpt16/pilot",
}
PILOTS = {
    "p02-tech-v3": "phase-P/external",
    "qwen16-tech-v3": "qwen16-P/review/Qwen",
    "gpt16-tech-v3": "gpt16-P/review/GPT-OSS",
}
PAPER = {
    "addendum": "formal-01/review-followup/Review-addendum.md",
    "comparison": "experiment-02/gpt16-P/review/assessment.md",
    **{
        k: "formal-01/crosscheck/" + k + ".csv"
        for k in ("generation", "outcomes", "paired", "references")
    },
}
HISTORIC = ("formal-01", "p03-history", "p03-generation")


def now():
    return datetime.now(timezone.utc).isoformat()


def safe(p):
    check(p.resolve() == p, "Unsafe path")
    return p


def environment():
    packages = {}
    for k in (
        "numpy",
        "gurobipy",
        "psutil",
        "mlx",
        "mlx-lm",
        "transformers",
        "tokenizers",
        "huggingface-hub",
        "jinja2",
    ):
        try:
            packages[k] = version(k)
        except PackageNotFoundError:
            packages[k] = None
    server_hash = None
    if packages["mlx-lm"]:
        from importlib.metadata import distribution

        server_hash = filehash(Path(distribution("mlx-lm").locate_file("mlx_lm/server.py")))
    return dict(
        python=sys.version, os=platform.platform(), packages=packages, server_sha=server_hash
    )


def code():
    files = [
        *ROOT.glob("*.py"),
        *(ROOT / "clsp").rglob("*.py"),
        *(ROOT / "audits/trigeiro").glob("*.py"),
        ROOT / "clsp/experiment02/protocol.md",
    ]
    head = (
        subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()
        if (ROOT / ".git").exists()
        else None
    )
    return dict(
        revision=head, source=digest({str(f.relative_to(ROOT)): filehash(f) for f in files})
    )


@contextmanager
def exclusive(root):
    # All Studio workers, including legacy actions, share one nonblocking lease.
    folder = safe(root / ".studio-locks")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with safe(folder / ".lease").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another Studio worker owns the research lease") from None
        yield


class Run:
    def __init__(self, folder, progress=None):
        self.folder = safe(folder)
        self.id = folder.name
        self.progress_callback = progress
        self.meta = read(safe(folder / "studio.json"))
        self.seal = digest(self.meta)
        self.config = self.meta["config"]
        self.status = read(safe(folder / "progress.json"))
        check(
            self.status["seal"] == self.seal and self.meta["id"] == self.id,
            "Frozen settings changed",
        )

    def update(self, **changes):
        self.status.update(**changes, updated=now())
        atomic(self.folder / "progress.json", self.status)

    def progress(self, stage, slot, count):
        self.update(stage=stage, slot=slot, completed=count)
        self.progress_callback(
            stage=stage, slot=slot, completed=count, planned=self.meta["planned"]
        )

    def paused(self):
        return (self.folder / "pause").exists()

    def finish(self, summary):
        atomic(self.folder / "metrics.json", summary)
        atomic(self.folder / "export.json", dict(run=self.meta, metrics=summary))
        self.update(state="complete", completed=self.meta["planned"], metrics_hash=digest(summary))


class Manager:
    def __init__(self, root=ROOT, demo=False):
        self.root = Path(root).resolve()
        self.demo = demo

    def profile(self, model):
        if self.demo:
            check(model in models.MODELS, "Unknown model")
            return dict(
                model=model,
                port=models.port_for(model),
                options=["default", *models.llm.reasoning_options(model)],
                online=False,
                context=None,
                revision=None,
                serial=False,
                command="Demo is read-only. See the Guide for local setup.",
            )
        return models.profile(model)

    def client(self, p, research=True):
        return models.Transport(p, research)

    def base(self, design):
        return safe(self.root / design.storage)

    def paper(self, key):
        check(not self.demo and key in PAPER, "Unknown document")
        return safe(self.root / "reports" / PAPER[key])

    def history(self, key, full):
        if key in HISTORIC:
            folder = safe(self.root / "research_runs" / key)
            s = read(safe(folder / "state.json"))
            m = s["manifest"]
            config = dict(
                experiment="01",
                mode=m["kind"],
                seed=m["seed"],
                size=m["size"],
                replications=m["replications"],
                model=m["generation"]["model"],
                generation=controls(m["generation"]),
                repair=controls(m["repair"]),
            )
            metrics = first_results(s, folder) if full else {}
            planned = m["generation_requests"]
            version_id = m["version"]
        else:
            folder = safe(self.root / "reports/experiment-02" / PILOTS[key])
            m = read(safe(folder / "deployment-check.json"))
            config = dict(
                experiment="02",
                mode="pilot",
                seed="recorded",
                replications=2,
                model=m["sampling"]["model"],
                generation=controls(m["sampling"]),
            )
            planned = 54
            version_id = "v3"
            metrics = {}
            if full:
                with safe(folder / "slots.csv").open() as f:
                    rows = list(csv.DictReader(f))
                metrics = {
                    k: sum(r[k] == "True" for r in rows)
                    for k in (
                        "qualified",
                        "verified_feasible",
                        "model_ready",
                        "demand_scorable",
                        "cutoff",
                        "spec_ok",
                    )
                }
                diag = read(safe(folder / "pilot.json"))
                metrics.update(
                    requests=len(rows),
                    seconds=sum(float(r["request_s"]) for r in rows),
                    tokens=sum(int(r["completion"]) for r in rows),
                    verdict=diag["verdict"],
                    issues=diag["review"],
                    projected=diag["projected"]["0"]["elapsed"],
                )
                metrics["cases"] = [
                    {
                        k: r.get(k)
                        for k in (
                            "slot",
                            "status",
                            "qualified",
                            "work",
                            "bound",
                            "gap",
                            "peak_server",
                        )
                    }
                    for r in rows
                ]
        return dict(
            id=key,
            version=version_id,
            config=config,
            planned=planned,
            historical=True,
            state="archived",
            location=str(folder.relative_to(self.root)),
            metrics=metrics,
            revision=m.get("declared_checkpoint_revision") or m.get("snapshot", {}).get("revision"),
        )

    def folder(self, key):
        check(
            isinstance(key, str)
            and re.fullmatch(r"[0-9]{2}-[0-9a-f]{32}", key)
            and key[:2] in DESIGNS,
            "Unknown run",
        )
        return safe(self.base(DESIGNS[key[:2]]) / key)

    def get(self, key, full=True):
        check(not self.demo, "Demo contains no private records")
        if key in (*HISTORIC, *PILOTS):
            return self.history(key, full)
        run = Run(self.folder(key))
        out = {**run.meta, **run.status}
        if full and (run.folder / "manifest.json").exists():
            native = read(safe(run.folder / "manifest.json"))
            check(native.get("studio") == run.seal, "Manifest provenance changed")
            if "archive" in out:
                check(digest(native) == out["archive"], "Sealed manifest changed")
        if full and "metrics_hash" in out:
            metrics = read(safe(run.folder / "metrics.json"))
            check(digest(metrics) == out["metrics_hash"], "Metrics changed")
            out["metrics"] = metrics
        return out

    def index(self):
        if self.demo:
            return []
        ids = [*HISTORIC, *PILOTS]
        for a in DESIGNS.values():
            ids.extend(
                p.parent.name
                for p in self.base(a).glob("??-*/studio.json")
                if re.fullmatch(a.id + "-[0-9a-f]{32}", p.parent.name)
            )
        rows = []
        for key in ids:
            try:
                rows.append(self.get(key, False))
            except FileNotFoundError:
                continue
        return sorted(rows, key=lambda x: x.get("created", ""), reverse=True)

    def default(self, exp, parent=None):
        check(exp in DESIGNS, "Unknown design")
        if parent:
            old = self.get(parent, False)
            check(
                old["config"]["experiment"] == exp and old["config"]["mode"] != "historical",
                "Select a generation study",
            )
            return old["config"]
        return DESIGNS[exp].default()

    def preview(self, data):
        c = data["config"]
        exp = c["experiment"]
        parent = data.get("parent")
        base = self.default(exp, parent)
        check(
            isinstance(c, dict) and set(c) == set(base) and c["mode"] in ("pilot", "formal"),
            "Unexpected settings",
        )
        check(not parent or c["mode"] == base["mode"], "Repeat cannot change phase")
        recorded = (
            exp == "02"
            and c["mode"] == "pilot"
            and c["seed"] == "recorded"
            and parent
            and base["seed"] == "recorded"
        )
        check(
            type(c["seed"]) is int
            and 0 <= c["seed"] < 2**32
            or exp == "02"
            and c["mode"] == "formal"
            and c["seed"] is None
            or recorded,
            "Invalid schedule seed",
        )
        for k in ("generation", "repair"):
            if k in c:
                check(
                    set(c[k]) == {"tokens", "reasoning", "temperature"}, "Invalid sampling controls"
                )
        protocol(c)
        formal = c["mode"] == "formal"
        design = DESIGNS[exp]
        design.validate(c)
        spec = design.describe(c)
        p = self.profile(c["model"])
        blockers = []
        if shutil.disk_usage(self.root).free < 5 * 2**30:
            blockers.append("Less than 5 GiB available")
        if not self.demo and not environment()["packages"]["gurobipy"]:
            blockers.append("Install Gurobi and configure a licence")
        if self.demo:
            blockers.append("Demo is read-only")
        elif not p["online"]:
            blockers.append(p.get("error", "Offline"))
        elif not p["serial"]:
            blockers.append("Reconnect using the serial server command")
        else:
            try:
                client = self.client(p)
                for msg in spec["prompts"].values():
                    client.tokens(dict(protocol(c)["generation"], messages=msg))
                for body in protocol(c).values():
                    check(
                        body["max_tokens"] < client.context, "Completion exceeds available context"
                    )
            except Exception as exc:
                blockers.append(
                    str(exc) if isinstance(exc, ValueError) else "Local tokenizer unavailable"
                )
        if exp == "02" and not (self.root / "reports/trigeiro-audit/settings.json").is_file():
            blockers.append("Verified local historical audit required")
        review = None
        if design.requires_review and formal:
            approved = data.get("pilot")
            if not approved:
                blockers.append("Select a reviewed pilot with identical settings")
            else:
                prior = self.get(approved)
                review = prior.get("review")
                if (
                    not review
                    or prior.get("code") != code()
                    or prior.get("environment") != environment()
                    or prior["config"]["experiment"] != "02"
                    or prior["config"]["mode"] != "pilot"
                    or protocol(prior["config"]) != protocol(c)
                    or prior.get("deployment") != models.identity(p)
                ):
                    blockers.append("Matching reviewed pilot required")
                else:
                    review = dict(
                        review, pilot=approved, seal=prior["seal"], metrics=prior["metrics_hash"]
                    )
        name = data.get("name", "")
        check(isinstance(name, str) and len(name) <= 80, "Name too long")
        diff = {k: [base[k], v] for k, v in c.items() if v != base[k]}
        meta = dict(
            config=c,
            parent=parent,
            name=name,
            version=spec["version"],
            planned=spec["planned"],
            studio_version="2.0",
            client=dict(
                endpoint=f"http://127.0.0.1:{p['port']}/v1/chat/completions",
                stream=False,
                timeout_s=1200,
                retries=0,
                context_ceiling=32768,
            ),
            deployment=models.identity(p),
            review=review,
            matching="Fresh independent formal assignment and schedule. Private seed generated at freeze."
            if design.requires_review and formal
            else "Seeded schedule. No outcomes copied.",
            prompt_hashes={k: digest(v) for k, v in spec["prompts"].items()},
        )
        if recorded:
            master = self.pilot_seed(parent)
            meta.update(
                matching="Match the parent synthetic pilot order and sampling seeds. No outcomes copied.",
                pilot_seed_hash=digest(master),
            )
        if parent:
            record = self.get(parent, False)
            for k, old, new in [
                (
                    "revision",
                    record.get("revision") or record.get("deployment", {}).get("revision"),
                    p["revision"],
                ),
                ("design version", record["version"], meta["version"]),
            ]:
                if old != new:
                    diff[k] = [old, new]
        return dict(
            **spec,
            location=str(design.storage),
            model=p,
            changes=diff,
            blockers=blockers,
            meta=meta,
            confirmation=digest([data["id"], meta]),
        )

    def pilot_seed(self, key):
        if key in PILOTS:
            base = self.root / "runs/experiment-02" / PILOT_ROOTS[key] / key
        else:
            base = self.folder(key)
            check(Run(base).config["mode"] == "pilot", "Cannot reuse a formal draw")
        return read(safe(base / "seed.json"))

    def action(self, data, progress):
        check(not self.demo, "Read-only demo")
        op = data["action"]
        check(
            op in ("start", "freeze", "launch", "resume", "recover", "review", "reference"),
            "Unknown action",
        )
        fresh = op in ("start", "freeze")
        if fresh:
            preview = self.preview(data)
            check(
                not preview["blockers"] and preview["confirmation"] == data.get("confirmation"),
                "Review preflight again",
            )
            m = preview["meta"]
            c = m["config"]
            check(
                (op == "freeze")
                == (DESIGNS[c["experiment"]].requires_review and c["mode"] == "formal"),
                "Incorrect launch gate",
            )
            key = data["id"]
            folder = self.folder(key)
            check(key.startswith(c["experiment"] + "-") and not folder.exists(), "Duplicate launch")
        else:
            check(
                set(data) <= set(("id", "action", "reason", "seal", "budget")),
                "Frozen settings cannot change",
            )
            key = data["id"]
            folder = self.folder(key)
            run = Run(folder, progress)
            check(run.seal == data.get("seal"), "Refresh run")
            c = run.config
            m = run.meta
            state = run.status["state"]
            if op == "review":
                check(
                    c["experiment"] == "02"
                    and c["mode"] == "pilot"
                    and state == "complete"
                    and not run.status.get("review"),
                    "Only completed Studio pilots can be reviewed",
                )
                metrics = self.get(key)["metrics"]
                check(
                    metrics["verdict"] != "BLOCKED"
                    and metrics["projected"]
                    and len(data.get("reason", "").strip()) >= 20,
                    "Resolve issues and document the pilot decision",
                )
                check(
                    data.get("budget") == metrics["budget"]
                    and shutil.disk_usage(self.root).free >= metrics["budget"]["disk_bytes"],
                    "Confirm current disk and time requirements",
                )
                run.update(
                    review=dict(
                        budget=metrics["budget"],
                        at=now(),
                        reason=data["reason"],
                        serial_hours=metrics["projected"]["slow"] / 3600,
                        offline_hours=189,
                    )
                )
                return
            check(
                state
                in {
                    "resume": ("paused", "running"),
                    "recover": ("interrupted", "running"),
                    "launch": ("frozen",),
                    "reference": ("complete", "offline", "offline paused"),
                }[op],
                "Wrong stage or duplicate action",
            )
            if op == "reference":
                check(
                    c["mode"] == "formal" and data.get("budget") == run.status.get("budget"),
                    "Confirm the offline budget",
                )
            check(
                m["environment"] == environment() and m["code"] == code(),
                "Changed source or environment. Restore the frozen version.",
            )
        client = None
        if op != "reference":
            p = self.profile(c["model"])
            client = self.client(p)
            check(models.identity(p) == m["deployment"], "Changed deployment")
            signature = client.fingerprint()
            if not fresh:
                check(signature == m["weights"], "Snapshot changed")
            if m["review"]:
                check(
                    shutil.disk_usage(self.root).free >= m["review"]["budget"]["disk_bytes"],
                    "Insufficient disk",
                )
                check(
                    signature == self.get(m["review"]["pilot"], False)["weights"],
                    "Reviewed weights changed",
                )
        if fresh:
            # Import the optional solver before claiming the run.
            import gurobipy

            check(gurobipy.gurobi.version(), "Solver unavailable")
            folder.mkdir(mode=0o700, parents=True, exist_ok=False)
            m.update(
                id=key,
                location=str(folder.relative_to(self.root)),
                weights=signature,
                created=now(),
                code=code(),
                environment=environment(),
            )
            atomic(folder / "studio.json", m)
            atomic(folder / "progress.json", dict(seal=digest(m), state="running", completed=0))
            run = Run(folder, progress)
        if DESIGNS[c["experiment"]].requires_review and c["mode"] == "formal":
            # Recovery may never authorize an unlaunched frozen study.
            if op == "launch":
                run.update(launched=now())
            elif not fresh:
                check(run.status.get("launched"), "Separate formal launch required")
        review = data.get("reason", "").strip() if op in ("recover", "reference") else ""
        if op == "recover":
            check(len(review) >= 10, "Document the recovery decision")
        if review:
            atomic(
                folder / "decisions" / (uuid4().hex + ".json"),
                dict(reason=review, at=now(), operation=op),
            )
        if not fresh:
            (folder / "pause").unlink(missing_ok=True)
        if fresh and m.get("pilot_seed_hash"):
            run.pilot_seed = self.pilot_seed(m["parent"])
            check(digest(run.pilot_seed) == m["pilot_seed_hash"], "Parent pilot seed changed")
        run.update(state="offline" if op == "reference" else "running", error=None)
        try:
            DESIGNS[c["experiment"]].execute(run, client, op, review)
            if run.status["state"] in ("running", "offline"):
                run.update(state="offline paused" if op == "reference" else "paused")
        except models.BeforeDispatch as exc:
            run.update(state="paused", error=str(exc))
            raise
        except Exception as exc:
            run.update(
                state="offline paused" if op == "reference" else "interrupted",
                error=str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
            )
            raise
