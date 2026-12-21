"""Integration checks for the local web workflow with an isolated output tree."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from clsp import history, paths
from clsp.studio import server as studio
from clsp.workflows import generate
from clsp.workflows import repair as repair_module


def sample(capacity):
    return {
        "num_products": 2,
        "num_periods": 4,
        "demand": [[1] * 4, [1] * 4],
        "capacity": [capacity] * 4,
        "production_time": [1, 1],
        "setup_time": [1, 1],
        "setup_cost": [1, 1],
        "holding_cost": [1, 1],
        "initial_inventory": [0, 0],
    }


class StudioTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(
            patch.multiple(
                paths, INSTANCES_DIR=base / "instances", IIS_DIR=base / "iis"
            )
        )
        self.enterContext(
            patch.multiple(
                history,
                INSTANCES_DIR=paths.INSTANCES_DIR,
                EVENTS_FILE=base / "history" / "events.jsonl",
                RESULTS_FILE=base / "history" / "results.csv",
            )
        )
        self.enterContext(
            patch.object(studio, "connection", return_value={"online": True})
        )
        self.generate = self.enterContext(
            patch.object(generate, "request_instance_json")
        )
        self.repair = self.enterContext(
            patch.object(repair_module, "request_instance_json")
        )
        self.options = {
            "action": "generate",
            "products": 2,
            "periods": 4,
            "prompt": "Variable demand.",
            "auto": True,  # Even a stale browser cannot opt into automatic actions.
        }
        self.stages = []

    def progress(self, stage, **fields):
        self.stages.append(stage)

    def current(self):
        return next(r for r in studio.state()["rows"] if r["latest"])

    def step(self, action):
        row = self.current()
        studio.run_experiment(
            {
                "action": action,
                "filename": row["filename"],
                "digest": row["input_sha256"],
            },
            self.progress,
        )

    def test_generation_waits_for_explicit_solve(self):
        self.generate.return_value = json.dumps(sample(5)), 1
        studio.run_experiment(self.options, self.progress)
        prompt = self.generate.call_args.args[1]
        self.assertIn("Variable demand.", prompt)
        self.assertIn("Demand is a 2x4", prompt)
        self.assertEqual(set(self.stages), {"generate"})
        self.assertEqual(self.current()["feasibility"], "Pending")
        self.step("solve")
        self.repair.assert_not_called()
        row = self.current()
        self.assertEqual(row["feasibility"], "Feasible")
        self.assertEqual(row["workload"], [2] * 4)
        self.assertEqual(row["user_prompt"], prompt)

    def test_manual_repair_uses_iis_and_waits_for_test(self):
        self.generate.return_value = json.dumps(sample(1)), 1
        self.repair.return_value = json.dumps(sample(4)), 1
        studio.run_experiment(self.options, self.progress)
        self.step("solve")
        self.repair.assert_not_called()
        row = self.current()
        target = {
            "action": "repair",
            "filename": row["filename"],
            "digest": row["input_sha256"],
        }
        with self.assertRaisesRegex(ValueError, "changed"):
            studio.run_experiment({**target, "digest": "bad"}, self.progress)
        self.step("repair")
        raw = paths.iis_path_for("instance_001.json").read_text()
        self.assertIn(raw, self.repair.call_args.args[1])
        self.assertEqual(self.current()["feasibility"], "Pending")
        self.assertEqual(self.current()["used"], 1)
        self.step("solve")
        self.assertEqual(self.current()["feasibility"], "Feasible")
        with self.assertRaisesRegex(ValueError, "latest"):
            studio.run_experiment(target, self.progress)
        self.assertEqual(self.repair.call_count, 1)

    def test_project_efforts_and_explicit_repair_overrides(self):
        self.generate.return_value = json.dumps(sample(1)), 1
        self.repair.return_value = json.dumps(sample(1)), 1
        with patch.multiple(
            studio.llm, GENERATION_REASONING="low", REPAIR_REASONING="high"
        ):
            defaults = studio.state()["defaults"]
            self.assertEqual(
                (defaults["generation"], defaults["repair"]), ("low", "high")
            )
            studio.run_experiment(self.options, self.progress)
            self.assertEqual(self.generate.call_args.kwargs["reasoning_effort"], "low")
            for overrides, expected in [
                ({}, "high"),
                ({"repair": "low"}, "low"),
                ({"repair": None}, None),
            ]:
                self.step("solve")
                row = self.current()
                studio.run_experiment(
                    {
                        "action": "repair",
                        "filename": row["filename"],
                        "digest": row["input_sha256"],
                        **overrides,
                    },
                    self.progress,
                )
                self.assertEqual(
                    self.repair.call_args.kwargs["reasoning_effort"], expected
                )

    def test_qwen_uses_model_default_and_rejects_gpt_effort(self):
        opts = {**self.options, "model": "mlx-community/Qwen3-8B-4bit"}
        self.generate.return_value = json.dumps(sample(1)), 1
        studio.run_experiment(opts, self.progress)
        self.assertIsNone(self.generate.call_args.kwargs["reasoning_effort"])
        self.step("solve")
        row = self.current()
        repair = {
            "action": "repair",
            "model": opts["model"],
            "filename": row["filename"],
            "digest": row["input_sha256"],
        }
        with self.assertRaisesRegex(ValueError, "Invalid reasoning"):
            studio.run_experiment({**repair, "repair": "high"}, self.progress)
        self.repair.assert_not_called()
        self.repair.return_value = json.dumps(sample(4)), 1
        studio.run_experiment({**repair, "repair": "off"}, self.progress)
        self.assertEqual(self.repair.call_args.kwargs["reasoning_effort"], "off")
        with self.assertRaisesRegex(ValueError, "Invalid reasoning"):
            studio.run_experiment({**self.options, "generation": "on"}, self.progress)

    def test_three_unsuccessful_repairs_then_new_experiment(self):
        self.generate.return_value = json.dumps(sample(1)), 1
        self.repair.return_value = json.dumps(sample(2)), 1
        studio.run_experiment(self.options, self.progress)
        self.step("solve")
        for attempt in (1, 2, 3):
            self.step("repair")
            self.assertEqual(self.current()["used"], attempt)
            self.assertEqual(self.current()["feasibility"], "Pending")
            self.step("solve")
            self.assertEqual(self.current()["feasibility"], "Infeasible")
        with self.assertRaises(repair_module.RepairLimitReached):
            self.step("repair")
        self.assertEqual(self.repair.call_count, 3)
        studio.run_experiment(self.options, self.progress)
        self.assertEqual(self.current()["used"], 0)

    def test_invalid_inputs_never_publish(self):
        self.generate.return_value = json.dumps(sample(1)), 1
        with self.assertRaisesRegex(ValueError, "Expected 3 products"):
            studio.run_experiment({**self.options, "products": 3}, self.progress)
        with self.assertRaises(ValueError):
            studio.active_file("../archive/instance_001.json")
        with self.assertRaises(ValueError):
            studio.generation_options({**self.options, "periods": 0})
        self.assertFalse(history.load_results())
