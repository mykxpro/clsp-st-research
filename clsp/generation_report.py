"""Read-only views of Controlled v1 operations. No solver or MLX imports."""

import itertools
from collections import Counter, defaultdict
from statistics import median

import experiment_history as history
from clsp.controlled import BANDS, BLOCKS, DEFAULT_SEED, SIZES, VERSION, plan

OUTCOMES = (
    "saved",
    "started_only",
    "interrupted",
    "transport_error",
    "truncated",
    "invalid_json",
    "validation_error",
    "save_error",
    "other_error",
)
STATES = ("Feasible", "Infeasible", "Undetermined", "Pending", "Missing")
CAUSES = ("first", "later", "passes")
POSSIBILITY = ("yes", "no", "unknown")


def operations(events):
    """Fold starts and terminal records once per ID, retaining start order."""
    by_id = {}
    for e in events:
        if e.get("stage") not in {"generation_started", "generation_finished", "generation_error"}:
            continue
        key = e.get("operation_id")
        if not key or (e.get("design") or {}).get("version") != VERSION:
            continue
        if key not in by_id or e["stage"] != "generation_started":
            by_id[key] = e
    return list(by_id.values())


def slot(e):
    return (e["num_products"], e["num_periods"], e["design"]["pressure"], e["design"]["replicate"])


def used_slots(series, model, phase, seed):
    used = set()
    for e in operations(history._events()):
        d = e["design"]
        if d["series"] != series:
            continue
        if (d["phase"], d["seed"]) != (phase, seed):
            raise ValueError(
                "This series already uses a different phase or seed. Use a fresh series ID."
            )
        if e["model"] == model:
            used.add(slot(e))
    return used


def next_request(series, model, phase="pilot", seed=DEFAULT_SEED):
    """Pick a single unstarted plan entry, including failures as consumed slots."""
    schedule = plan(series, phase, seed)
    used = used_slots(series, model, phase, seed)
    for row in schedule:
        d = row["controlled"]
        if (row["products"], row["periods"], d.pressure, d.replicate) not in used:
            return row
    return None


def generation_rows(events=None, results=None):
    """Join only successful originals to the live CSV using both identity fields."""
    events = history._events() if events is None else events
    results = history.load_results() if results is None else results
    states = {
        (r["filename"], r["input_sha256"]): r.get("feasibility")
        for r in results
        if str(r.get("attempt")) == "0"
    }
    rows = []
    for e in operations(events):
        outcome = e.get("outcome", "other_error")
        if e["stage"] == "generation_started":
            outcome = "started_only"
        elif e.get("error_type") in {"KeyboardInterrupt", "SystemExit", "InterruptedError"}:
            outcome = "interrupted"
        item = {**e, "outcome": outcome, "state": None}
        if outcome == "saved":
            r = e["result"]
            status = states.get((r["filename"], r["input_sha256"]))
            item["state"] = status if status in STATES else "Missing"
        rows.append(item)
    return rows


def cause(m):
    if m["first_negative_period"] == 1:
        return "first"
    return "later" if m["first_negative_period"] else "passes"


def counts(rows):
    saved = [r for r in rows if r["outcome"] == "saved"]
    measures = [r["metrics"] for r in saved]
    infeasible = [r["metrics"] for r in saved if r["state"] == "Infeasible"]
    exact = {m["input_sha256"] for m in measures}
    physical = {m["physical_sha256"] for m in measures}
    eligible = {
        m["physical_sha256"]
        for m in infeasible
        if m["in_profile"] and m["target_possible"] == "yes"
    }
    return {
        "requests": len(rows),
        "outcomes": Counter(r["outcome"] for r in rows),
        "states": Counter(r["state"] for r in saved),
        "hits": Counter(
            key
            for m in measures
            for key in ("nominal_hit", "pressure_hit", "joint_hit", "in_profile")
            if m[key]
        ),
        "realised": Counter(m["realised_pressure"] for m in measures),
        "misses": Counter(k for m in measures for k in m["misses"]),
        "possible": Counter(m["target_possible"] for m in measures),
        "conflicts": Counter((cause(m), m["target_possible"]) for m in infeasible),
        "exact_unique": len(exact),
        "physical_unique": len(physical),
        "eligible": len(eligible),
        "exact_duplicates": len(saved) - len(exact),
        "physical_duplicates": len(saved) - len(physical),
    }


def _table(headers, rows):
    def line(values):
        return "| " + " | ".join(str(v).replace("|", r"\|") for v in values) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *map(line, rows)])


def _diagnostic(group, summary):
    observed = defaultdict(list)
    for row in group:
        if row["outcome"] == "saved":
            observed[slot(row)[:3]].append(100 * row["metrics"]["lot_for_lot_ratio"])
    lines = [
        "### Pilot diagnostic",
        "Observed lot-for-lot percentages by requested level (median and range)",
    ]
    for size in SIZES:
        samples = [observed[*size, b] for b in BANDS]
        if not all(samples):
            verdict = "insufficient coverage"
        elif all(max(a) < min(b) for a, b in itertools.pairwise(samples)):
            verdict = "ordered and disjoint"
        else:
            verdict = "overlapping or out of order"
        labels = [
            f"{label} {median(v):.2f}% [{min(v):.2f}, {max(v):.2f}]" if v else f"{label} missing"
            for label, v in zip(BANDS, samples)
        ]
        lines.append(f"- {size[0]}×{size[1]} · {', '.join(labels)} · {verdict}")
    total = summary["states"]["Infeasible"]
    first = sum(summary["conflicts"]["first", p] for p in POSSIBILITY)
    saved = summary["outcomes"]["saved"]
    eligible = summary["eligible"]
    lines.append(
        f"First-period shortage accounts for {first}/{total} proven infeasible originals. "
        f"Impossible targets occur in {summary['possible']['no']}/{saved} saved originals "
        f"({summary['possible']['unknown']} unknown)."
    )
    lines.append(
        f"**{eligible} distinct physical cases** qualify for paired repair. "
        + (
            "No eligible cases yet."
            if not eligible
            else "Compare this pool with the paired study's required sample size before proceeding."
        )
    )
    return "\n\n".join(lines)


def _group_report(series, model, phase, seed, group):
    settings = {
        (
            r.get("temperature"),
            r.get("configured_reasoning"),
            r.get("max_tokens"),
            r.get("response_model") or model,
        )
        for r in group
    }
    summary = counts(group)
    planned = BLOCKS[phase]
    by_cell = defaultdict(list)
    for r in group:
        by_cell[slot(r)[:3]].append(r)
    sections = [
        f"## {VERSION} · {series} · {model} · {phase} · seed {seed}",
        (
            f"{len(group)}/{9 * planned} requests started. {summary['outcomes']['saved']} originals saved. "
            f"{summary['exact_unique']} unique inputs and {summary['physical_unique']} unique physical instances. "
            f"{summary['exact_duplicates']} exact repeats and {summary['physical_duplicates']} physical repeats."
        ),
        ("**Mixed settings** " if len(settings) > 1 else "Settings ")
        + ", ".join(
            f"{m} / temperature {t} / {effort or 'default'} / {limit} tokens"
            for t, effort, limit, m in sorted(settings, key=str)
        ),
    ]
    cells = []
    for n, t in SIZES:
        for b in BANDS:
            c = counts(by_cell[n, t, b])
            cells.append((f"{n}×{t} {b}", c))
    cells.append(("All", summary))

    def table(headers, values):
        return _table(["Requested", *headers], ([label, *values(c)] for label, c in cells))

    sections += [
        "### Request outcomes",
        table(
            ["Started", "Unstarted", *OUTCOMES],
            lambda c: [
                c["requests"],
                (planned * 9 if c is summary else planned) - c["requests"],
                *(c["outcomes"][k] for k in OUTCOMES),
            ],
        ),
        "### Saved originals",
        (
            "Hit counts use Saved as denominator. Repeats count occurrences after the first within each row. "
            "The All row deduplicates across cells."
        ),
        table(
            [
                "Saved",
                "Nominal",
                "Pressure",
                "Both",
                "In profile",
                "Exact repeats",
                "Physical repeats",
                "Unique exact",
                "Unique physical",
                "Eligible unique",
            ],
            lambda c: [
                c["outcomes"]["saved"],
                *(c["hits"][k] for k in ("nominal_hit", "pressure_hit", "joint_hit", "in_profile")),
                c["exact_duplicates"],
                c["physical_duplicates"],
                c["exact_unique"],
                c["physical_unique"],
                c["eligible"],
            ],
        ),
        "Realised bands and target existence among saved originals",
        table(
            [*BANDS, "outside", "Possible", "Impossible", "Unknown"],
            lambda c: [
                *(c["realised"][k] for k in (*BANDS, "outside")),
                *(c["possible"][k] for k in POSSIBILITY),
            ],
        ),
        "### Original solver outcomes and target existence",
        (
            "Each triplet gives **possible / impossible / unknown** among proven infeasible originals. "
            "First and later denote the earliest negative prefix. Pass means all prefixes passed."
        ),
        table(
            [*STATES, "First", "Later", "Pass"],
            lambda c: [
                *(c["states"][k] for k in STATES),
                *(
                    " / ".join(str(c["conflicts"][cause, p]) for p in POSSIBILITY)
                    for cause in CAUSES
                ),
            ],
        ),
        (
            "In profile requires validated controlled integer data, both utilisation hits and a nonnegative first margin. "
            "Eligibility also requires proven original infeasibility and target possibility. It measures the available case pool."
        ),
        "### Profile checks missed (multiple per original)",
        table(
            ["Condition counts"],
            lambda c: [", ".join(f"{k} × {v}" for k, v in sorted(c["misses"].items())) or "—"],
        ),
        _diagnostic(group, summary),
    ]
    return "\n\n".join(sections)


def summary_markdown(series=None, model=None, *, phase="pilot", seed=DEFAULT_SEED):
    """Read the current history. Supply series and model to show an empty plan too."""
    groups = defaultdict(list)
    for row in generation_rows():
        d = row["design"]
        if (series is None or d["series"] == series) and (model is None or model == row["model"]):
            groups[d["series"], row["model"], d["phase"], d["seed"]].append(row)
    if not groups and series and model:
        plan(series, phase, seed)
        groups[series, model, phase, seed] = []
    if not groups:
        return "No Controlled v1 requests recorded."
    sections = []
    for key, rows in groups.items():
        series_models = {other[1] for other in groups if other[0] == key[0]}
        if len(series_models) > 1:
            sections.append(
                "**Multiple models in this series.** Counts are shown separately by requested model."
            )
        sections.append(_group_report(*key, rows))
    return "\n\n".join(sections)
