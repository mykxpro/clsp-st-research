"""Regression tests use temporary output folders and never contact the model server."""

import csv
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import clsp_model
import experiment_history as history
import generate_instance as generate
import repair_instance as repair
from clsp import llm, paths
from clsp.instances import input_digest
from clsp.llm import parse_instance_json, request_instance_json, response_usage
from clsp.reporting import comparison_markdown


def benchmark():
    """One unit of capacity per period cannot meet three simultaneous demands."""
    return {
        "num_products": 3,
        "num_periods": 5,
        "demand": [[1] * 5 for _ in range(3)],
        "capacity": [1] * 5,
        "production_time": [1] * 3,
        "setup_time": [1] * 3,
        "setup_cost": [1] * 3,
        "holding_cost": [1] * 3,
        "initial_inventory": [0] * 3,
    }


def response(instance, *, finish="stop"):
    """Stub the shared request boundary, including the metadata used by history."""

    def request(*args, event, **options):
        event.update(finish_reason=finish, response_model=options["model"])
        return json.dumps(instance), 0.125

    return request


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(
            patch.multiple(paths, INSTANCES_DIR=root / "instances", IIS_DIR=root / "iis")
        )
        self.enterContext(
            patch.multiple(
                history,
                INSTANCES_DIR=paths.INSTANCES_DIR,
                RESULTS_FILE=root / "history" / "experiment_results.csv",
                EVENTS_FILE=root / "history" / "experiment_events.jsonl",
            )
        )
        self.data = benchmark()

    def generate_original(self):
        with patch.object(generate, "request_instance_json", response(self.data)):
            return generate.generate_instance(model="generator")

    def test_effort_for_generation_failed_repair_and_saved_repair(self):
        def reply(data, finish="stop"):
            message = SimpleNamespace(content=json.dumps(data))
            choice = SimpleNamespace(finish_reason=finish, message=message)
            return SimpleNamespace(choices=[choice], model="local/gpt-oss-20b")

        with patch("openai.OpenAI") as client:
            create = client.return_value.__enter__.return_value.chat.completions.create
            create.side_effect = [
                reply(self.data),
                reply({}, "length"),
                reply({**self.data, "capacity": [6] * 5}),
            ]
            original = generate.generate_instance(
                model="local/gpt-oss-20b", reasoning_effort="medium"
            )
            clsp_model.solve_instance(original)
            with self.assertRaises(repair.RepairTokenLimit):
                repair.repair_instance(original, reasoning_effort="low")
            candidate = repair.repair_instance(original, reasoning_effort="high")
            clsp_model.solve_instance(candidate)
            calls = [call.kwargs for call in create.call_args_list]
        self.assertEqual(
            [call["extra_body"]["chat_template_kwargs"]["reasoning_effort"] for call in calls],
            ["medium", "low", "high"],
        )
        self.assertEqual(
            [call["max_tokens"] for call in calls],
            [llm.GENERATION_MAX_TOKENS, llm.REPAIR_MAX_TOKENS, llm.REPAIR_MAX_TOKENS],
        )
        self.assertNotIn("/no_think", calls[1]["messages"][0]["content"])
        self.assertEqual(
            [r["reasoning_effort"] for r in history.load_results()], ["medium", "high"]
        )
        self.assertEqual(history.load_repair_history()[1][0]["reasoning_effort"], "low")
        self.assertIn("low", comparison_markdown())
        history.RESULTS_FILE.unlink()
        clsp_model.recover_results()
        self.assertEqual(
            [r["reasoning_effort"] for r in history.load_results()], ["medium", "high"]
        )

    def test_effort_is_optional_and_model_specific(self):
        with patch("openai.OpenAI") as client:
            create = client.return_value.__enter__.return_value.chat.completions.create
            message = SimpleNamespace(content="{}")
            create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=message)])
            for model, effort in (("Qwen3", "low"), ("gpt-oss-20b", None)):
                event = {}
                request_instance_json(
                    "system",
                    "prompt",
                    model=model,
                    reasoning_effort=effort,
                    temperature=0.3,
                    event=event,
                )
                self.assertIsNone(create.call_args.kwargs["extra_body"])
                self.assertIsNone(event["reasoning_effort"])
            with self.assertRaisesRegex(ValueError, "reasoning effort"):
                request_instance_json(
                    "system", "prompt", model="gpt-oss-20b", reasoning_effort="off", temperature=0.3
                )
            self.assertEqual(create.call_count, 2)

    def test_qwen_thinking_uses_a_boolean_and_survives_solve_and_recovery(self):
        model = "mlx-community/Qwen3-8B-4bit"
        with patch("openai.OpenAI") as client:
            create = client.return_value.__enter__.return_value.chat.completions.create
            create.side_effect = [
                SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(data)))],
                    model=model,
                )
                for data in (self.data, {**self.data, "capacity": [6] * 5})
            ]
            original = generate.generate_instance(model=model, reasoning_effort="off")
            clsp_model.solve_instance(original)
            candidate = repair.repair_instance(original, model=model, reasoning_effort="on")
            clsp_model.solve_instance(candidate)
            for call, enabled in zip(create.call_args_list, (False, True), strict=True):
                self.assertEqual(
                    call.kwargs["extra_body"],
                    {"chat_template_kwargs": {"enable_thinking": enabled}},
                )
        history.RESULTS_FILE.unlink()
        clsp_model.recover_results()
        self.assertEqual([r["reasoning_effort"] for r in history.load_results()], ["off", "on"])

    def test_previous_csv_keeps_unknown_effort_on_next_write(self):
        self.generate_original()
        previous = history.load_results()[0]
        del previous["reasoning_effort"]
        with history.RESULTS_FILE.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=history.PRE_EFFORT_COLUMNS)
            writer.writeheader()
            writer.writerow(previous)
        self.generate_original()
        self.assertEqual(history.load_results()[0], {**previous, "reasoning_effort": ""})

    def test_paths_numbering_and_no_overwrite(self):
        original = self.generate_original()
        self.assertEqual(original, paths.INSTANCES_DIR / "instance_001.json")
        with self.assertRaises(FileExistsError):
            paths.save_candidate(original, {})
        self.assertEqual(json.loads(original.read_bytes()), self.data)
        self.assertEqual(history.load_results()[0]["filename"], original.name)
        self.assertTrue(history.EVENTS_FILE.is_file())
        repaired = original.with_name("instance_001_repaired_003.json")
        paths.save_candidate(repaired, self.data)
        self.assertEqual(paths.select_instance(original.name), repaired)
        self.assertEqual(paths.select_instance(original.name, resume_latest=False), original)
        paths.IIS_DIR.mkdir()
        (paths.IIS_DIR / "instance_009_iis.ilp").touch()
        self.assertEqual(generate.next_original().name, "instance_010.json")
        self.assertEqual(paths.latest_version(), repaired)

    def test_incomplete_generation_never_publishes_json(self):
        with (
            patch.object(generate, "request_instance_json", response(self.data, finish="length")),
            self.assertRaisesRegex(ValueError, "token limit"),
        ):
            generate.generate_instance()
        self.assertFalse(list(paths.candidate_files()))
        self.assertFalse(history.load_results())

    def test_model_output_and_fixed_parameters(self):
        answer = json.dumps(self.data)
        prefix = "<|channel|>analysis<|message|>{}<|end|>"
        with self.assertRaises(ValueError):
            parse_instance_json(prefix)
        self.assertEqual(
            parse_instance_json(prefix + "<|channel|>final<|message|>" + answer), self.data
        )
        self.assertEqual(parse_instance_json("<think>example</think>" + answer), self.data)
        message = SimpleNamespace(content=prefix)
        stats = response_usage(SimpleNamespace(choices=[SimpleNamespace(message=message)]))
        self.assertTrue(stats["reasoning_detected"])
        self.assertIsNone(stats["reasoning_tokens"])
        for bad in (
            {"setup_time": [2, 1, 1]},
            {"capacity": [True] * 5},
            {"holding_cost": [float("inf")] * 3},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                repair.validate_repair(json.dumps({**self.data, **bad}), self.data)

    def test_solve_repair_and_retry_history(self):
        original = self.generate_original()
        self.assertEqual(clsp_model.solve_instance(original.name)["feasibility"], "Infeasible")
        self.assertTrue((paths.IIS_DIR / "instance_001_iis.ilp").is_file())
        with patch.object(repair, "request_instance_json", response({}, finish="length")):
            for _ in range(2):
                with self.assertRaises(repair.RepairTokenLimit):
                    repair.repair_instance(original.name, model="other")
        with (
            patch.object(repair, "request_instance_json", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            repair.repair_instance(original.name)
        self.assertEqual(len(history.load_results()), 1)
        fixed = {**self.data, "capacity": [6] * 5}
        with patch.object(repair, "request_instance_json", response(fixed)):
            candidate = repair.repair_instance(original.name)
        self.assertEqual(candidate.name, "instance_001_repaired_003.json")
        with (
            patch.object(repair, "request_instance_json") as request,
            self.assertRaises(repair.NoCurrentIIS),
        ):
            repair.repair_instance(original.name)
        request.assert_not_called()
        result = clsp_model.solve_instance(candidate)
        self.assertEqual(result["feasibility"], "Feasible")
        self.assertEqual(result["objective"], 15)
        self.assertFalse(paths.iis_path_for(candidate).exists())
        rows = history.load_results()
        self.assertEqual([row["attempt"] for row in rows], ["0", "3"])
        self.assertEqual(rows[1]["llm_model"], "generator")
        self.assertEqual(rows[1]["parameters_preserved"], "1")
        self.assertIn("token limit", comparison_markdown(model_filter="other"))
        self.assertNotIn("token limit", comparison_markdown(originals_only=True))
        self.assertNotIn("token limit", comparison_markdown(model_filter="generator"))
        self.assertNotIn("Model", comparison_markdown(show_model=False))

    def test_attempt_cap_and_isolation(self):
        original = self.generate_original()
        clsp_model.solve_instance(original)
        with patch.object(
            repair, "request_instance_json", side_effect=response({}, finish="length")
        ) as request:
            for _ in range(repair.MAX_REPAIRS):
                with self.assertRaises(repair.RepairTokenLimit):
                    repair.repair_instance(original)
            with self.assertRaises(repair.RepairLimitReached):
                repair.repair_instance(original)
            self.assertEqual(request.call_count, repair.MAX_REPAIRS)
        other = self.generate_original()
        used, failures = history.load_repair_history()
        self.assertEqual(len(failures), repair.MAX_REPAIRS)
        self.assertNotIn((other.name, input_digest(self.data)), used)
        self.assertNotIn((original.name, input_digest({})), used)
        self.assertNotIn("token limit", comparison_markdown(other.stem))

    def test_recovery_replaces_missing_iis_and_keeps_measurements(self):
        original = self.generate_original()
        clsp_model.solve_instance(original)
        before = history.load_results()[0]
        paths.iis_path_for(original).unlink()
        self.assertEqual(clsp_model.recover_results()["recovered"], 1)
        self.assertTrue(paths.has_current_iis(original))
        self.assertEqual(clsp_model.recover_results()["skipped"], 1)
        after = history.load_results()[0]
        for field in ("llm_model", "llm_seconds", "solve_seconds", "source"):
            self.assertEqual(before[field], after[field])

    def test_missing_csv_recovery_restores_only_verified_measurements(self):
        original = self.generate_original()
        clsp_model.solve_instance(original)
        before = history.load_results()[0]
        history.RESULTS_FILE.unlink()
        self.assertEqual(clsp_model.recover_results()["recovered"], 1)
        after = history.load_results()[0]
        self.assertEqual(after["source"], "reconstructed")
        for field in ("llm_model", "llm_seconds", "solve_seconds"):
            self.assertEqual(before[field], after[field])
        original.write_text(json.dumps({**self.data, "capacity": [6] * 5}))
        self.assertEqual(clsp_model.recover_results()["recovered"], 1)
        self.assertEqual(history.load_results()[-1]["llm_model"], "")

    def test_legacy_retries_are_replayed_once(self):
        original = self.generate_original()
        error = {
            "input": original.name,
            "input_sha256": input_digest(self.data),
            "finish_reason": "length",
        }
        for operation_id in ("first", "first", "second"):
            history.log_event("repair_error", operation_id=operation_id, **error)
        used, failures = history.load_repair_history()
        self.assertEqual(used[(original.name, input_digest(self.data))], 2)
        self.assertEqual([row["repair_attempt"] for row in failures], [1, 2])


if __name__ == "__main__":
    unittest.main()
