"""Locate active experiments independently of the caller's working directory."""

import json
import os
import re
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
INSTANCES_DIR = OUTPUT_DIR / "instances"
IIS_DIR = OUTPUT_DIR / "iis"
HISTORY_DIR = OUTPUT_DIR / "history"


def instance_identity(path):
    """Return the original file and repair number (0 for original)."""
    path = Path(path)
    match = re.fullmatch(r"(instance_\d+)(?:_repaired(?:_(\d+))?)?\.json", path.name)
    if not match:
        raise ValueError(f"Unexpected instance filename: {path.name}")
    original_stem, repair_number = match.groups()
    if repair_number is not None:
        attempt = int(repair_number)
    else:
        attempt = int(path.stem.endswith("_repaired"))  # Legacy first repair.
    return path.with_name(original_stem + ".json"), attempt


def resolve_instance(path):
    """Expand a bare notebook or CLI filename, leaving explicit paths intact."""
    path = Path(path).expanduser()
    if path.parent == Path("."):
        managed = INSTANCES_DIR / path.name
        if managed.exists() or not path.is_file():
            return managed
    return path.resolve()


def candidate_name(path):
    """Keep portable filenames in the CSV and distinguish explicit external inputs."""
    path = Path(path).resolve()
    if path.parent in (INSTANCES_DIR, IIS_DIR):
        return path.name
    return os.path.relpath(path, PROJECT_ROOT)


def iis_path_for(path):
    """Keep solver diagnostics separate, even for equal filenames from other folders."""
    path = resolve_instance(path)
    directory = IIS_DIR
    if path.parent != INSTANCES_DIR:
        namespace = sha256(str(path.parent).encode()).hexdigest()[:12]
        directory = IIS_DIR / namespace
    return directory / f"{path.stem}_iis.ilp"


def has_current_iis(path):
    """An IIS is usable only if the corresponding input has not changed since."""
    path = resolve_instance(path)
    iis = iis_path_for(path)
    return (
        iis.is_file()
        and iis.stat().st_size > 0
        and iis.stat().st_mtime_ns >= path.stat().st_mtime_ns
    )


def candidate_files():
    """Only scan active instances. The archive is deliberately outside this tree."""
    for path in sorted(INSTANCES_DIR.glob("instance_*.json")):
        if path.is_file():
            try:
                instance_identity(path)
            except ValueError:
                continue
            yield path


def next_original(results):
    """Reserve numbers still referenced by a candidate, a diagnostic or the CSV."""
    names = [row["experiment"] for row in results]
    for folder in (INSTANCES_DIR, IIS_DIR):
        names.extend(path.name for path in folder.glob("instance_*"))
    numbers = (
        int(match[1]) for name in names if (match := re.match(r"^instance_(\d+)(?:[_.]|$)", name))
    )
    return INSTANCES_DIR / f"instance_{max(numbers, default=0) + 1:03d}.json"


def latest_version(original=None):
    """Choose the highest numbered experiment and repair, regardless of modification time."""
    if original is None:
        originals = [p for p in candidate_files() if instance_identity(p)[1] == 0]
        if not originals:
            raise FileNotFoundError(
                f"No original instances in {INSTANCES_DIR}. Generate one first."
            )
        original = max(originals, key=lambda path: int(path.stem.split("_")[1]))
    else:
        original, _ = instance_identity(resolve_instance(original))

    if not original.is_file():
        raise FileNotFoundError(f"Missing original instance: {original}")

    versions = [original]
    for path in original.parent.glob(original.stem + "_repaired*.json"):
        if path.is_file() and re.fullmatch(
            re.escape(original.stem) + r"_repaired(?:_\d+)?\.json", path.name
        ):
            versions.append(path)
    return max(versions, key=lambda path: (instance_identity(path)[1], path.name))


def select_instance(filename=None, *, resume_latest=True):
    """Resume by original or repaired filename, or explicitly select an exact version."""
    if filename is None or resume_latest:
        return latest_version(filename)
    path = resolve_instance(filename)
    instance_identity(path)
    if not path.is_file():
        raise FileNotFoundError(f"Missing instance: {path}")
    return path


def save_candidate(path, instance):
    """Publish a complete JSON file without replacing an existing experiment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Linking a complete temporary file fails atomically if another writer won.
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8") as temporary:
        json.dump(instance, temporary, indent=4, allow_nan=False)
        temporary.flush()
        os.fsync(temporary.fileno())
        os.link(temporary.name, path)
