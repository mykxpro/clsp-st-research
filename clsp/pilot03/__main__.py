"""Defaults to printing the dry manifest. Execution requires an explicit flag."""

import argparse
import json
import sys
from contextlib import redirect_stdout

from .api import dispatch
from .design import SEED
from .study import Study, status


def run_paired(study, key):
    """Stop the whole sequence on an interruption. Only resume after recovery."""
    for arm in study.slots[key]["order"]:
        while True:
            branch = study.read()["cases"][key]["branches"][arm]
            phase = status(branch)
            if phase in ("feasible", "exhausted", "unresolved"):
                break
            if phase != "ready":
                return
            record = study.repair(key, arm, len(branch["calls"]) + 1)
            if record.get("model_mismatch"):
                return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="plan",
        choices=[
            "plan",
            "view",
            "solve",
            "generate",
            "repair",
            "reference",
            "recover",
            "report",
            "export",
            "paired",
        ],
    )
    parser.add_argument("--study")
    parser.add_argument("--kind", choices=["historical", "pilot", "formal"], default="historical")
    parser.add_argument("--size", choices=["3x5", "6x15"])
    parser.add_argument("--replications", type=int, help="Formal only, default 50 per phrasing")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--case")
    parser.add_argument("--arm", choices=list("ABC"))
    parser.add_argument("--attempt", type=int)
    parser.add_argument("--reason")
    parser.add_argument("--execute", action="store_true")
    a = parser.parse_args()
    if a.action not in ("plan", "view", "report") and not a.execute:
        parser.error("Write actions require --execute. Use plan or view to preview.")
    study = Study(
        a.study
        or {"historical": "p03-history", "pilot": "p03-generation", "formal": "formal-01"}[a.kind],
        a.kind,
        a.seed,
        tuple(map(int, a.size.split("x"))) if a.size else None,
        a.replications,
    )
    with redirect_stdout(sys.stderr):
        if a.action == "paired":
            if a.kind == "pilot" or a.case not in study.slots:
                parser.error("Select a paired study case")
            c = study.read()["cases"].get(a.case)
            if not c or not c["initial"]:
                study.solve(a.case)
            if not study.read()["cases"][a.case]["branches"]:
                parser.error("No proven infeasible original. Inspect the solve before continuing.")
            run_paired(study, a.case)
            result = dispatch(study, "view", a.case)["outcomes"]
        else:
            result = dispatch(study, a.action, a.case, a.arm, a.attempt, a.reason)
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
