"""Format notebook comparisons without requiring a running solver or LLM."""

from experiment_history import load_repair_history, load_results


def _table(headers, rows, show_model):
    """Keep model details together in both tables."""
    indexes = [
        i for i, label in enumerate(headers) if show_model or label not in {"Model", "Effort"}
    ]

    def line(values):
        return "| " + " | ".join(str(values[i]).replace("|", r"\|") for i in indexes) + " |"

    numeric = {"Attempt", "Capacity", "Utilisation", "Objective", "Token limit"}
    alignment = ["---:" if label in numeric else ":---" for label in headers]
    return "\n".join([line(headers), line(alignment), *(line(row) for row in rows)])


def _candidate_table(results, show_model):
    if not results:
        return "No saved versions match these filters."

    count = len({row["experiment"] for row in results})
    headers = [
        "Instance",
        "Attempt",
        "Model",
        "Effort",
        "Capacity",
        "Utilisation",
        "Target",
        "Feasibility",
        "Parameter preservation",
        "Objective",
        "Source",
    ]
    labels = {"1": "Yes", "0": "No"}
    rows = []
    for row in results:
        rows.append(
            [
                f"`{row['filename']}`",
                row["attempt"],
                row["llm_model"] or "Unknown",
                row.get("reasoning_effort") or "—",
                row["total_capacity"],
                f"{float(row['utilisation_pct']):.2f}%",
                labels.get(row["target_met"], "—"),
                row["feasibility"],
                labels.get(row.get("parameters_preserved"), "—"),
                f"{float(row['objective']):,.2f}" if row["objective"] else "—",
                row["source"],
            ]
        )
    summary = f"**Experiments** · {count} &nbsp;&nbsp; **Saved versions** · {len(rows)}"
    return summary + "\n\n" + _table(headers, rows, show_model)


def comparison_markdown(
    experiment=None, *, show_model=True, model_filter=None, originals_only=False
):
    """Apply the same experiment and model filters to results and failed repairs."""
    results = [
        row
        for row in load_results(experiment)
        if (not originals_only or int(row["attempt"]) == 0)
        and (model_filter is None or (row["llm_model"] or "Unknown") == model_filter)
    ]
    report = _candidate_table(results, show_model)
    if originals_only:
        return report

    # A truncated response consumes an attempt but has no solver outcome.
    _, failures = load_repair_history()
    rows = []
    for failure in failures:
        if experiment is not None and failure["experiment"] != experiment:
            continue
        model = failure.get("response_model") or failure.get("model") or "Unknown"
        if model_filter is None or model == model_filter:
            rows.append(
                [
                    failure["input"],
                    failure["repair_attempt"],
                    model,
                    failure.get("reasoning_effort") or "—",
                    failure.get("max_tokens", "—"),
                ]
            )
    if rows:
        report += f"\n\n**Repairs that hit the token limit** · {len(rows)}\n\n"
        report += _table(["Input", "Attempt", "Model", "Effort", "Token limit"], rows, show_model)
    return report
