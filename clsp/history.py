"""Maintain candidate summaries and a chronological log of experiment operations."""

import csv
import fcntl
import json
import math
import os
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from clsp.instances import (
    TARGET_RANGE,
    TARGET_UTILISATION,
    fixed_parameters_match,
    input_digest,
    production_workload,
)
from clsp.paths import (
    HISTORY_DIR,
    INSTANCES_DIR,
    PROJECT_ROOT,
    candidate_name,
    iis_path_for,
    instance_identity,
    resolve_instance,
)

RESULTS_FILE = HISTORY_DIR / "experiment_results.csv"
EVENTS_FILE = HISTORY_DIR / "experiment_events.jsonl"

PREVIOUS_COLUMNS = [
    "experiment",
    "attempt",
    "filename",
    "feasibility",
    "objective",
    "total_capacity",
    "production_workload",
    "utilisation_pct",
    "deviation_pp",
    "target_met",
    "solver_status",
    "optimal",
    "llm_model",
    "llm_seconds",
    "solve_seconds",
    "file_modified_utc",
    "source",
    "input_sha256",
]
PRE_EFFORT_COLUMNS = PREVIOUS_COLUMNS + [
    "num_products",
    "num_periods",
    "target_utilisation_pct",
    "parameters_preserved",
    "iis_file",
    "updated_utc",
]
COLUMNS = PRE_EFFORT_COLUMNS + ["reasoning_effort"]


def now():
    return datetime.now(UTC).isoformat()


def log_event(stage, **details):
    """Append one complete JSON object, including when several processes are active."""
    line = json.dumps({"utc": now(), "stage": stage, **details}, default=str)
    EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS_FILE.open("a", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        file.write(line + "\n")
        file.flush()
        os.fsync(file.fileno())


@contextmanager
def operation(stage, *, skip_exceptions=(), **details):
    """Link the start and outcome of each call without swallowing failures."""
    details["operation_id"] = uuid4().hex
    log_event(f"{stage}_started", **details)
    start = time.perf_counter()
    try:
        yield details
    except skip_exceptions as exc:
        log_event(
            f"{stage}_skipped",
            **details,
            reason=str(exc),
            wall_seconds=time.perf_counter() - start,
        )
        raise
    except (Exception, KeyboardInterrupt, SystemExit) as exc:
        log_event(
            f"{stage}_error",
            **details,
            error_type=type(exc).__name__,
            error=str(exc),
            wall_seconds=time.perf_counter() - start,
        )
        raise
    else:
        log_event(f"{stage}_finished", **details, wall_seconds=time.perf_counter() - start)


def _events():
    """Stream complete events under the same advisory lock used by writers."""
    if not EVENTS_FILE.exists():
        return
    with EVENTS_FILE.open(encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_SH)
        for number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as error:
                # A missing failure could silently reset an experiment's budget.
                raise ValueError(f"Invalid event at {EVENTS_FILE}, line {number}.") from error
            yield event


def recorded_measurements():
    """Find model IDs and timings for rebuilding a missing CSV from matching JSON."""
    measurements = {}
    for event in _events():
        row = event.get("result")
        if not isinstance(row, dict) or not row.get("input_sha256") or not row.get("filename"):
            continue
        key = (row["filename"], row["input_sha256"])
        data = measurements.setdefault(key, {})
        for field in ("llm_model", "llm_seconds", "solve_seconds", "reasoning_effort"):
            value = row.get(field)
            if value is not None and value != "":
                data[field] = value
    return measurements


def load_repair_history():
    """Return attempts used per candidate and token-limit failures in log order."""
    used = {}
    failures = []
    seen = set()
    for event in _events():
        stage = event.get("stage")
        truncated = stage == "repair_error" and event.get("finish_reason") == "length"
        if not truncated and stage != "repair_finished":
            continue
        operation_id = event.get("operation_id")
        if operation_id and operation_id in seen:
            continue
        if operation_id:
            seen.add(operation_id)

        # Older events have no attempt number. Replay them in order, carrying
        # the count forward when a saved proposal becomes the next input.
        source = event["input"]
        original, version = instance_identity(source)
        key = (source, event["input_sha256"])
        attempt = max(used.get(key, version) + 1, event.get("repair_attempt", 0))
        used[key] = attempt
        if truncated:
            failures.append({**event, "experiment": original.stem, "repair_attempt": attempt})
        else:
            result = event["result"]
            output = (result.get("filename") or event["filename"], result["input_sha256"])
            used[output] = max(attempt, int(result["attempt"]))
    return used, failures


def candidate_details(path, instance):
    """Record fixed-parameter checks when the original can be verified."""
    preserved = None
    try:
        original, attempt = instance_identity(path)
    except ValueError:
        # Gurobi can also solve user-supplied JSON with arbitrary filenames.
        original, attempt = path, 0
    if attempt:
        try:
            original_data = json.loads(original.read_text())
        except (OSError, ValueError):
            original_data = None
        if isinstance(original_data, dict):
            preserved = int(fixed_parameters_match(instance, original_data))
    return {
        "experiment": original.stem,
        "attempt": attempt,
        "num_products": instance["num_products"],
        "num_periods": instance["num_periods"],
        "target_utilisation_pct": TARGET_UTILISATION * 100,
        "parameters_preserved": preserved,
    }


def load_results(experiment=None):
    """Read all versions, optionally restricted to one experiment such as instance_003."""
    if not RESULTS_FILE.exists():
        return []
    with RESULTS_FILE.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames not in (COLUMNS, PRE_EFFORT_COLUMNS, PREVIOUS_COLUMNS):
            raise ValueError(f"Unexpected columns in {RESULTS_FILE}. Check the file before saving.")
        rows = list(reader)
        if reader.fieldnames == PRE_EFFORT_COLUMNS:
            # Keep historical effort unknown. The next normal save writes the new header.
            for row in rows:
                row["reasoning_effort"] = ""
    if experiment is not None:
        rows = [row for row in rows if row["experiment"] == experiment]
    return rows


def _write_results(rows):
    # Publish a complete CSV so an interrupted update cannot truncate the history.
    with TemporaryDirectory(dir=RESULTS_FILE.parent) as directory:
        temporary = Path(directory) / RESULTS_FILE.name
        with temporary.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(RESULTS_FILE)


def existing_record(path, instance, rows=None):
    """Match both filename and content so a reused filename cannot inherit a solve."""
    name = candidate_name(resolve_instance(path))
    digest = input_digest(instance)
    if rows is None:
        rows = load_results()
    return next(
        (row for row in rows if row["filename"] == name and row["input_sha256"] == digest),
        None,
    )


@contextmanager
def _edit_results():
    # The lock must survive replacement of the CSV by a concurrent writer.
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    directory = os.open(RESULTS_FILE.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        rows = load_results()
        if rows and list(rows[0]) == PREVIOUS_COLUMNS:
            for row in rows:
                _upgrade_row(row)
        yield rows
        rows.sort(key=lambda item: (item["experiment"], int(item["attempt"])))
        _write_results(rows)
    finally:
        os.close(directory)


def _upgrade_row(row):
    """Enrich legacy records only from matching inputs. Keep original measurements."""
    for column in COLUMNS[len(PREVIOUS_COLUMNS) :]:
        row[column] = ""
    name = row["filename"]
    for path in (INSTANCES_DIR / name, PROJECT_ROOT / name, PROJECT_ROOT / "archive" / name):
        try:
            instance = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if input_digest(instance) == row["input_sha256"]:
            row.update(candidate_details(path, instance))
            iis = iis_path_for(path)
            if row["feasibility"] == "Infeasible" and iis.is_file():
                row["iis_file"] = candidate_name(iis)
            break
    row["updated_utc"] = now()
    log_event("candidate_imported", filename=row["filename"], result=row)


def record_candidate(
    path,
    instance,
    *,
    llm_model=None,
    llm_seconds=None,
    reasoning_effort=None,
    result=None,
    reconstructed=False,
    measurements=None,
):
    """Add a saved candidate or merge a solve with its existing generation data."""
    path = resolve_instance(path)
    workload = production_workload(instance)
    capacity = sum(instance["capacity"])
    utilisation = workload / capacity
    details = candidate_details(path, instance)

    with _edit_results() as rows:
        row = existing_record(path, instance, rows)
        if row is None:
            row = {
                **details,
                "filename": candidate_name(path),
                "input_sha256": input_digest(instance),
                "feasibility": "Pending",
                "total_capacity": capacity,
                "production_workload": workload,
                "utilisation_pct": utilisation * 100,
                "deviation_pp": abs(utilisation - TARGET_UTILISATION) * 100,
                "target_met": int(TARGET_RANGE[0] <= utilisation <= TARGET_RANGE[1]),
                "file_modified_utc": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                "source": "reconstructed" if reconstructed else "observed",
            }
            if reconstructed and measurements:
                row.update(measurements.get((row["filename"], row["input_sha256"]), {}))
            rows.append(row)
        if llm_seconds is not None:
            row.update(
                llm_model=llm_model, llm_seconds=llm_seconds, reasoning_effort=reasoning_effort
            )
        if result is not None:
            if not math.isclose(float(row["utilisation_pct"]), result["utilisation"] * 100):
                raise ValueError(f"Recorded utilisation disagrees with the solve for {path.name}.")
            iis_file = ""
            if result["feasibility"] == "Infeasible":
                iis_file = candidate_name(iis_path_for(path))
            row.update(
                parameters_preserved=details["parameters_preserved"],
                feasibility=result["feasibility"],
                objective=result["objective"],
                solver_status=result["solver_status"],
                optimal=result["optimal"],
                solve_seconds=row.get("solve_seconds")
                if reconstructed
                else result["solve_seconds"],
                iis_file=iis_file,
                source=row["source"] if reconstructed else "observed",
            )
        row["updated_utc"] = now()
    return row
