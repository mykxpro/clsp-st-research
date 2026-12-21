"""Typed HTTP actions for the Studio shell. Only launch actions enter the serial worker."""

import json
from uuid import uuid4

from clsp.experiment02.design import atomic, check
from clsp.pilot03 import design

from .adapters import DESIGNS
from .models import MODELS


def walkthrough(exp):
    """Render teaching prompts using only deterministic, nonhistorical numbers."""
    from clsp.experiment02.design import instance
    from clsp.experiment02.fixtures import fixtures
    from clsp.experiment02.parse import assess
    from clsp.experiment02.solver import verify
    from clsp.instances import validate_instance

    if exp == "01":
        a = dict(
            num_products=2,
            num_periods=2,
            demand=[[40, 50], [45, 45]],
            capacity=[90, 110],
            production_time=[1, 1],
            setup_time=[5, 5],
            setup_cost=[100, 150],
            holding_cost=[1, 2],
            initial_inventory=[0, 0],
        )
        prompts = DESIGNS[exp].describe(dict(mode="formal", seed=1, size=[3, 5], replications=1))[
            "prompts"
        ]
        example = dict(
            num_products=3,
            num_periods=5,
            demand=[[14, 16, 15, 12, 18], [17, 14, 15, 16, 13], [14, 15, 15, 17, 14]],
            capacity=[90, 110, 100, 100, 100],
            production_time=[2] * 3,
            setup_time=[2] * 3,
            setup_cost=[100, 125, 150],
            holding_cost=[1, 2, 3],
            initial_inventory=[0] * 3,
        )
        validate_instance(example, benchmark=True)
        fixed = design.parse_capacity(example, '{"capacity":[96,104,100,100,100]}')
        verify(
            fixed,
            dict(production=example["demand"], inventory=[[0] * 5] * 3, setup=[[1] * 5] * 3),
            1875,
        )
        trace = dict(
            output=example,
            diagnosis=design.diagnostics(example, "capacity_0: time <= 90"),
            proposal=fixed["capacity"],
            nominal_pct=design.metrics(fixed)["utilisation_pct"],
            checked_cost=1875,
        )
        for arm in "ABC":
            prompts["Repair " + arm] = [
                dict(role="system", content=design.REPAIR_SYSTEM),
                dict(
                    role="user",
                    content=design.repair_text(
                        example,
                        example,
                        arm,
                        [],
                        "Illustrative excerpt only · capacity_0: time <= 90",
                    ),
                ),
            ]
        b = design.candidate(a, [95, 105])
        verify(
            b, dict(production=a["demand"], inventory=[[0, 0], [0, 0]], setup=[[1, 1], [1, 1]]), 500
        )
        return dict(
            prompts=prompts,
            trace=trace,
            example=a,
            checks=design.diagnostics(a, "capacity_0: time <= 90"),
            repair=dict(
                capacity=b["capacity"],
                schedule_cost=500,
                verification="Balance, setup, capacity and cost checked in Python",
            ),
        )
    if exp == "02":
        frame, proof = fixtures({})
        g = next(iter(frame))
        a = frame[g][0]
        flags, _, _ = assess(g, instance(a))
        return dict(
            prompts=DESIGNS[exp].describe(dict(mode="pilot"))["prompts"],
            example=json.loads(instance(a)),
            checks=flags,
            repair=dict(
                configuration=g,
                schedule_cost=proof[g]["objective"],
                verification="Synthetic feasible witness checked in Python. No optimality claim.",
            ),
        )
    raise ValueError("Unknown experiment")


def route(runner, data):
    mgr = runner.manager
    op = data["action"]
    if op == "catalog":
        return dict(
            demo=mgr.demo,
            models=[mgr.profile(k) for k in MODELS],
            experiments={k: v.name for k, v in DESIGNS.items()},
            runs=mgr.index(),
        )
    if op == "walkthrough":
        return walkthrough(data["experiment"])
    if op == "draft":
        exp = data["experiment"]
        return dict(id=exp + "-" + uuid4().hex, config=mgr.default(exp, data.get("parent")))
    if op == "preview":
        return mgr.preview(data)
    if op == "open":
        record = mgr.get(data["id"])
        if not record.get("historical") and record.get("state") in ("paused", "interrupted"):
            from .runs import code, environment

            if record["code"] != code() or record["environment"] != environment():
                # This warning belongs to the current view, never to the frozen evidence.
                record["recovery_blocker"] = (
                    "This run used different code or software. Its records are preserved. "
                    "Choose Repeat for a new run with the current version, or restore the "
                    "original version to recover this run."
                )
        return record
    if op == "compare":
        a, b = [mgr.get(data[k]) for k in ("id", "other")]
        check(
            a["id"] != b["id"]
            and all(a["config"][k] == b["config"][k] for k in ("experiment", "mode")),
            "Choose different runs of the same experiment and phase",
        )
        return [a, b]
    if op == "pause":
        job = runner.snapshot()
        check(job["running"] and job.get("run") == data["id"], "No matching worker")
        folder = mgr.folder(data["id"])
        check(folder.is_dir(), "Still preparing. Try again.")
        atomic(folder / "pause", True)
        return dict(pausing=True)
    if op == "clear":
        with runner.lock:
            if not runner.job["running"]:
                runner.job.pop("response", None)
        return {}
    check(not mgr.demo, "Demo is read-only")
    check(
        op in ("text", "start", "freeze", "launch", "resume", "recover", "reference", "review"),
        "Unknown action",
    )
    return runner.start(data, studio=True)
