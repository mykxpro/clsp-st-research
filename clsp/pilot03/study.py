"""One atomically checkpointed journal per study. All live actions are explicit."""

import fcntl
import json
import os
import re
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from clsp import history as legacy
from clsp import llm, paths
from clsp.instances import input_digest, validate_instance

from . import design as d
from . import solver

ROOT = paths.PROJECT_ROOT / "research_runs"
SOURCES = ("001", "002", "003", "004", "005", "006", "008")


def now():
    return datetime.now(UTC).isoformat()


def atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(obj, tmp, ensure_ascii=False, allow_nan=False, indent=2)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def historical():
    """Only import originals with matching recorded generation, solve and CSV evidence."""
    records = legacy.load_results()
    events = list(legacy._events())
    baseline = paths.PROJECT_ROOT / "docs" / "pilot-03" / "historical.json"
    frozen = (
        {r["case"]: r.get("digest") for r in _read(baseline)["slots"]} if baseline.exists() else {}
    )
    for key in SOURCES:
        name = f"instance_{key}.json"
        path = paths.INSTANCES_DIR / name
        info = {"case": key, "source": name}
        try:
            if path.is_symlink():
                raise ValueError("Symlink")
            a = json.loads(path.read_bytes())
            validate_instance(a)
            sha = input_digest(a)
            rows = [r for r in records if r["filename"] == name]
            gen = [
                x
                for x in events
                if x["stage"] == "generation_finished" and x.get("filename") == name
            ]
            proofs = [
                x for x in events if x["stage"] == "solve_finished" and x.get("filename") == name
            ]
            if (
                frozen.get(key, sha) != sha
                or len(rows) != 1
                or rows[0]["input_sha256"] != sha
                or rows[0]["feasibility"] != "Infeasible"
                or len(gen) != 1
                or gen[0]["result"]["input_sha256"] != sha
                or not proofs
                or any(
                    x["input_sha256"] != sha or x["result"]["feasibility"] != "Infeasible"
                    for x in proofs
                )
            ):
                raise ValueError("Missing or ambiguous source evidence")
            info.update(
                digest=sha, source_mode=(gen[0].get("design") or {}).get("version", "Manual")
            )
        except (ValueError, TypeError, KeyError, OSError) as exc:
            info["error"] = str(exc)
        yield info


def manifest(study="p03-history", kind="historical", seed=d.SEED, size=None, replications=None):
    if not isinstance(study, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,62}", study):
        raise ValueError("Invalid study ID")
    slots = d.schedule(kind, seed, size, replications)
    if kind == "historical":
        slots = list(historical())
    for row in slots:
        row["order"] = [] if kind == "pilot" else d.order(seed, row["case"])
        if kind == "historical" and "digest" in row:
            row["branches"] = [[study, row["case"], row["digest"], arm] for arm in row["order"]]
    return {
        "study": study,
        "kind": kind,
        "seed": seed,
        "size": list(size) if size else None,
        "replications": (len(slots) // 3 if kind == "formal" else 3 if kind == "pilot" else None),
        "version": d.VERSION,
        "slots": slots,
        "generation_requests": len(slots) if kind != "historical" else 0,
        "planned_historical_branches": 3 * sum("digest" in x for x in slots),
        "historical_call_ceiling": 9 * sum("digest" in x for x in slots),
        "declared_context_tokens": 131072,
        "declared_checkpoint_revision": "f356f2747216d7e98fee755df25987459fc19089",
        "solver_settings": solver.SETTINGS,
        "model_version": solver.MODEL_VERSION,
        "generation": d.settings("generation"),
        "repair": d.settings("repair"),
        "repair_system": d.digest(d.REPAIR_SYSTEM),
        "repair_template": d.digest(d.COMMON),
    }


def _read(path):
    return json.loads(path.read_bytes())


def request(system, text, stage, settings=None):
    return {
        "system": system,
        "prompt": text,
        "system_sha256": d.digest(system),
        "prompt_sha256": d.digest(text),
        "settings": settings if settings is not None else d.settings(stage),
    }


def send(record):
    """The caller has durably reserved the slot before entering this method."""
    started = time.monotonic()
    try:
        output, _ = llm.request_instance_json(
            record["system"], record["prompt"], event=record, **record["settings"]
        )
        record["model_mismatch"] = record.get("response_model") not in (
            None,
            record["settings"]["model"],
        )
        record["response_sha256"] = d.digest(output) if isinstance(output, str) else None
        record["outcome"] = "truncated" if record.get("finish_reason") == "length" else "returned"
        return output
    # Preserve the reservation for every client failure, including user interruption.
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
        record.update(
            outcome="interrupted" if isinstance(exc, KeyboardInterrupt) else "transport_error",
            error=f"{type(exc).__name__} {exc}",
        )
    finally:
        record["seconds"] = time.monotonic() - started


def reservation(payload):
    return dict(payload, request_id=uuid4().hex, started=now(), outcome="delivery_unknown")


def current(case, branch):
    return case["solves"][branch["current"]]


def history(branch):
    return [
        {k: call[k] for k in ("proposal", "invalid_vector", "outcome") if k in call}
        for call in branch["calls"]
    ]


def status(branch):
    calls = branch["calls"]
    if not calls:
        return "ready"
    outcome = calls[-1]["outcome"]
    if outcome == "feasible":
        return "feasible"
    if outcome in (
        "delivery_unknown",
        "transport_error",
        "interrupted",
        "solver_unresolved",
        "pending_solve",
    ):
        return outcome
    if len(calls) >= 3:
        return "unresolved" if any(r.get("delivery_uncertain") for r in calls) else "exhausted"
    return "ready"


class Study:
    def __init__(
        self,
        study="p03-history",
        kind="historical",
        seed=d.SEED,
        size=None,
        replications=None,
        root=None,
        profile=None,
        sender=None,
    ):
        self.spec = manifest(study, kind, seed, size, replications)
        self.sender = sender
        if profile:
            self.spec.update(profile)
        self.folder = Path(root or ROOT) / study
        if self.folder.is_symlink():
            raise ValueError("Unsafe study path")
        self.path = self.folder / "state.json"
        self.iis = self.folder / "iis"
        self.slots = {r["case"]: r for r in self.spec["slots"]}
        if self.path.exists():
            saved = _read(self.path)["manifest"]
            if saved != self.spec:
                # The immutable copy stays usable even if legacy files are later archived.
                if kind != "historical" or {**self.spec, "slots": saved["slots"]} != saved:
                    raise ValueError("Frozen study mismatch")
                self.spec = saved
                self.slots = {r["case"]: r for r in saved["slots"]}

    def read(self):
        state = (
            _read(self.path)
            if self.path.exists()
            else {"manifest": self.spec, "cases": {}, "generations": {}, "recoveries": []}
        )
        if state["manifest"] != self.spec:
            raise ValueError("Study design changed")
        for key, c in state["cases"].items():
            if input_digest(c["original"]) != c["digest"] or c["digest"] != self.slots[key].get(
                "digest", state["generations"].get(key, {}).get("output_digest")
            ):
                raise ValueError("Original digest mismatch")
            for arm, b in c["branches"].items():
                if len(b["calls"]) > 3 or any(
                    call["attempt"] != i for i, call in enumerate(b["calls"], 1)
                ):
                    raise ValueError("Invalid call sequence")
                if b["key"] != [self.spec["study"], key, c["digest"], arm]:
                    raise ValueError("Branch identity mismatch")
        return state

    @contextmanager
    def lock(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        with (self.folder / ".lock").open("a") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Study busy") from None
            yield self.read()

    def checkpoint(self, state):
        atomic(self.path, state)

    def preview(self, key, arm=None, state=None):
        state = state or self.read()
        if key not in self.slots:
            raise ValueError("Unknown case")
        row = self.slots[key]
        if arm is None:
            if self.spec["kind"] == "historical":
                return row
            text = d.generation_text(row["label"], row["products"], row["periods"])
            payload = request(
                d.GENERATION_SYSTEM_PROMPT, text, "generation", self.spec["generation"]
            )
            if (
                payload["prompt_sha256"] != row["sha256"]
                or payload["system_sha256"] != row["system_sha256"]
            ):
                raise ValueError("Prompt drift")
            return payload
        if self.spec["kind"] == "pilot":
            raise ValueError("Generation-only pilot")
        case = state["cases"].get(key)
        if not case or arm not in case["branches"]:
            raise ValueError("A proven infeasible original and a scheduled arm are required")
        b = case["branches"][arm]
        r = current(case, b)
        a = d.candidate(case["original"], r["capacity"])
        if (
            r["status"] != "infeasible"
            or input_digest(a) != r["input_digest"]
            or r["solve_id"] != b["current"]
            or r["model_version"] != solver.MODEL_VERSION
        ):
            raise ValueError("Candidate provenance mismatch")
        raw = None if arm == "A" else solver.verified_iis(a, r, self.iis)
        text = d.repair_text(case["original"], a, arm, history(b), raw)
        return request(d.REPAIR_SYSTEM, text, "repair", self.spec["repair"])

    def _add(self, s, key, a):
        if key in s["cases"]:
            raise ValueError("Already imported")
        validate_instance(a)
        if any(a["initial_inventory"]):
            raise ValueError("Nonzero inventory unsupported")
        s["cases"][key] = {
            "original": deepcopy(a),
            "digest": input_digest(a),
            "metrics": d.metrics(a),
            "solves": {},
            "initial": None,
            "branches": {},
        }
        self.checkpoint(s)

    def generate(self, key):
        with self.lock() as s:
            if self.spec["kind"] == "historical":
                raise ValueError("Historical cases are imported")
            if key != next((k for k in self.slots if k not in s["generations"]), None):
                raise ValueError("Select the next unstarted row")
            row = self.slots[key]
            r = reservation(self.preview(key, state=s))
            r.update(input_digest=r["prompt_sha256"])
            s["generations"][key] = r
            self.checkpoint(s)
            output = (self.sender or send)(r)
            if r["outcome"] == "returned":
                try:
                    a = llm.parse_instance_json(output, strict=True)
                    r["valid_json"] = True
                    validate_instance(
                        a, benchmark=True, dimensions=(row["products"], row["periods"])
                    )
                except (ValueError, TypeError, OverflowError) as exc:
                    r.update(
                        outcome="invalid_schema" if r.get("valid_json") else "invalid_json",
                        error=str(exc),
                    )
                else:
                    r.update(outcome="saved", output_digest=input_digest(a))
                    self._add(s, key, a)
            self.checkpoint(s)
            return r

    def _solve(self, c, capacity):
        a = d.candidate(c["original"], capacity)
        r = solver.solve(a, self.iis)
        r["capacity"] = capacity.copy()
        c["solves"][r["solve_id"]] = r
        return r

    def solve(self, key, recovery=None):
        with self.lock() as s:
            if key not in self.slots:
                raise ValueError("Unknown case")
            row = self.slots[key]
            if key not in s["cases"]:
                if self.spec["kind"] != "historical":
                    raise ValueError("Generate this row first")
                if "error" in row:
                    raise ValueError(row["error"])
                a = _read(paths.INSTANCES_DIR / row["source"])
                if input_digest(a) != row["digest"]:
                    raise ValueError("Source changed")
                self._add(s, key, a)
            c = s["cases"][key]
            if c["initial"]:
                old = c["solves"][c["initial"]]
                if not recovery or old["status"] != "unresolved":
                    raise ValueError("Already solved")
                s["recoveries"].append(
                    {"at": now(), "case": key, "old": old["solve_id"], "reason": recovery}
                )
            r = self._solve(c, c["original"]["capacity"])
            c["initial"] = r["solve_id"]
            if r["status"] == "infeasible" and self.spec["kind"] != "pilot":
                for arm in row["order"]:
                    c["branches"][arm] = {
                        "key": [self.spec["study"], key, c["digest"], arm],
                        "calls": [],
                        "current": r["solve_id"],
                    }
            self.checkpoint(s)
            return r

    def reference(self, key):
        with self.lock() as s:
            c = s["cases"][key]
            if c["solves"][c["initial"]]["status"] != "infeasible":
                raise ValueError("Proven infeasibility required")
            path = self.folder / "references" / (key + ".json")
            if path.exists() and _read(path)["status"] in ("optimal", "impossible"):
                raise ValueError("Reference complete")
            r = solver.reference(c["original"], self.iis)
            if path.exists():
                r["prior"] = _read(path)
            atomic(path, r)
            return r

    def _evaluate(self, s, c, b, call):
        if input_digest(d.candidate(c["original"], call["proposal"])) != call["output_digest"]:
            raise ValueError("Stored proposal digest mismatch")
        r = self._solve(c, call["proposal"])
        call["result_solve"] = r["solve_id"]
        if r["status"] == "unresolved":
            call["outcome"] = "solver_unresolved"
        else:
            call["outcome"] = r["status"]
            b["current"] = r["solve_id"]
        self.checkpoint(s)

    def repair(self, key, arm, attempt):
        with self.lock() as s:
            c = s["cases"][key]
            b = c["branches"][arm]
            if type(attempt) is not int or attempt != len(b["calls"]) + 1 or status(b) != "ready":
                raise ValueError("Stale attempt, completed branch or explicit recovery required")
            r = current(c, b)
            try:
                payload = self.preview(key, arm, s)
            except (ValueError, OSError) as exc:
                b["blocked"] = str(exc)
                self.checkpoint(s)
                raise
            b.pop("blocked", None)
            call = reservation(payload)
            call.update(
                attempt=attempt,
                input_digest=r["input_digest"],
                input_solve=r["solve_id"],
                iis_sha256=r.get("iis_sha256") if arm != "A" else None,
            )
            b["calls"].append(call)
            self.checkpoint(s)
            output = (self.sender or send)(call)
            if call["outcome"] == "returned":
                try:
                    a = d.parse_capacity(c["original"], output)
                except (ValueError, TypeError, OverflowError) as exc:
                    call.update(outcome="invalid", error=str(exc))
                    # Preserve numeric proposals that failed the contract without
                    # treating them as solved vectors or echoing arbitrary text.
                    invalid = d.invalid_vector(output)
                    if invalid is not None:
                        call["invalid_vector"] = invalid
                else:
                    cap = a["capacity"]
                    call.update(proposal=cap, output_digest=input_digest(a))
                    if cap == r["capacity"]:
                        call["outcome"] = "unchanged"
                    elif cap == c["original"]["capacity"] or any(
                        p.get("proposal") == cap for p in b["calls"][:-1]
                    ):
                        call["outcome"] = "repeat"
                    else:
                        call["outcome"] = "pending_solve"
            self.checkpoint(s)
            if call["outcome"] == "pending_solve":
                self._evaluate(s, c, b, call)
            return call

    def recover(self, key, arm, reason):
        """Never resend. Account for uncertain delivery or re-solve only the stored vector."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Document recovery reason")
        with self.lock() as s:
            c = s["cases"].get(key)
            item = {"at": now(), "case": key, "arm": arm, "reason": reason}
            if not arm:
                g = s["generations"][key]
                if (
                    g["outcome"] not in ("delivery_unknown", "transport_error", "interrupted")
                    or "acknowledged" in g
                ):
                    raise ValueError("No unknown delivery")
                g["acknowledged"] = now()
                item.update(request_id=g["request_id"], action="retain_missing")
            else:
                b = c["branches"][arm]
                st = status(b)
                item.update(previous=st, old=b["current"])
                if st in ("delivery_unknown", "transport_error", "interrupted"):
                    call = b["calls"][-1]
                    item.update(request_id=call["request_id"], action="reserve_used_slot")
                    call.update(
                        delivery_uncertain=True, original_error=st, outcome="unknown_counted"
                    )
                elif st in ("pending_solve", "solver_unresolved"):
                    call = b["calls"][-1]
                    item.update(
                        request_id=call["request_id"],
                        action="solve_only",
                        prior_solve=call.get("result_solve"),
                    )
                    s["recoveries"].append(item)
                    self._evaluate(s, c, b, call)
                    return item
                elif st == "ready" and arm in ("B", "C"):
                    old = current(c, b)
                    try:
                        solver.verified_iis(
                            d.candidate(c["original"], old["capacity"]), old, self.iis
                        )
                    except (ValueError, OSError):
                        pass
                    else:
                        raise ValueError("IIS already verified")
                    r = self._solve(c, old["capacity"])
                    if r["status"] != "infeasible":
                        raise ValueError("New solve did not confirm infeasibility")
                    # Refresh all branches sharing this exact input, retaining prior solves.
                    for other in c["branches"].values():
                        if other["current"] == old["solve_id"]:
                            other["current"] = r["solve_id"]
                            other.pop("blocked", None)
                    item.update(action="refresh_iis", new=r["solve_id"])
                else:
                    raise ValueError("No recovery required")
            s["recoveries"].append(item)
            self.checkpoint(s)
            return item
