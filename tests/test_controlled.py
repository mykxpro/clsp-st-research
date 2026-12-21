"""Controlled v1 regression checks. All data and model replies are synthetic."""

import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import gurobipy as gp
from gurobipy import GRB

from clsp import history, llm, paths, solver
from clsp.instances import input_digest, validate_instance
from clsp.studio import server as studio
from clsp.workflows import generate as generation
from clsp.workflows import repair as repair_module
from clsp.workflows.controlled import BANDS, SIZES, VERSION, Controlled, measure, plan, target_test
from clsp.workflows.generation_report import counts, generation_rows, next_request, summary_markdown


def instance(demand, capacity, setup):
    n = len(demand)
    return {
        "num_products": n,
        "num_periods": len(capacity),
        "demand": demand,
        "capacity": capacity,
        "production_time": [1] * n,
        "setup_time": setup,
        "setup_cost": [50] * n,
        "holding_cost": [1] * n,
        "initial_inventory": [0] * n,
    }


def fixture(n=3, t=5, band="medium"):
    """Zero-sum demand deviations and a first-period buffer, only for tests."""
    demand = []
    for i in range(n):
        row = [45] * t
        row[1 + i] = 55 + i
        row[-1] = 35 - i
        demand.append(row)
    setup = [{"low": 8, "medium": 18, "high": 30}[band]] * n
    setup[0] -= 1
    setup[-1] += 1
    j = instance(demand, [120 * n, 80 * n] + [100 * n] * (t - 2), setup)
    j["production_time"] = [1, 2, 3] * (n // 3)
    return j


def metrics(j, level="medium"):
    return measure(j, products=3, periods=5, pressure=level)


def independent_minimum(j):
    """Variable capacities and remaining-demand linking, independent of fixed capacities."""
    with gp.Model() as m:
        m.Params.OutputFlag = 0
        items = range(j["num_products"])
        periods = range(j["num_periods"])
        x = m.addVars(items, periods)
        y = m.addVars(items, periods, vtype=GRB.BINARY)
        stock = m.addVars(items, periods)
        capacity = m.addVars(periods, vtype=GRB.INTEGER, lb=1)
        for t in periods:
            for i in items:
                previous = stock[i, t - 1] if t else j["initial_inventory"][i]
                m.addConstr(previous + x[i, t] == j["demand"][i][t] + stock[i, t])
                m.addConstr(x[i, t] <= sum(j["demand"][i][t:]) * y[i, t])
            m.addConstr(
                gp.quicksum(
                    j["production_time"][i] * x[i, t] + j["setup_time"][i] * y[i, t] for i in items
                )
                <= capacity[t]
            )
        m.setObjective(capacity.sum())
        m.optimize()
        if m.Status != GRB.OPTIMAL:
            raise AssertionError("Independent minimum was not proven")
        return m.ObjVal


class DesignTests(unittest.TestCase):
    def test_baseline_and_all_nine_cells(self):
        for prompt, digest in [
            (
                generation.GENERATION_USER_PROMPT,
                "c2911d552f98350430dd7b34f18c20fcf9233187ae723a985469871b2db292f8",
            ),
            (
                generation.generation_prompt(6, 15, "Test."),
                "45ef78ff4d289ec54a5a1d20b607d0de68845926b9de8aec78edd65f2c7275a8",
            ),
        ]:
            self.assertEqual(hashlib.sha256(prompt.encode()).hexdigest(), digest)
        for (n, t), level in product(SIZES, BANDS):
            with self.subTest(n=n, t=t, level=level):
                d = Controlled("never-in-prompt", level)
                text = generation.generation_prompt(n, t, controlled=d)
                self.assertEqual(text.count("Return exactly these JSON fields:"), 1)
                self.assertNotIn(d.series, text)
                self.assertEqual(
                    text,
                    generation.generation_prompt(
                        n, t, controlled=Controlled("other", level, 2, seed=12)
                    ),
                )
                for val in (
                    f"{n} products and {t} periods",
                    f"{n}x{t}",
                    f"near {n * t * 100}.",
                    f"near {n * t * 90}.",
                    f"near {n * BANDS[level].setup_per_product}.",
                    f"near {BANDS[level].aim}%",
                    f"sum of {n * 2}.",
                    f"between {70 * n} and {130 * n}",
                ):
                    self.assertIn(val, text)
                j = fixture(n, t, level)
                validate_instance(j, benchmark=True, dimensions=(n, t))
                result = measure(j, products=n, periods=t, pressure=level)
                self.assertTrue(result["in_profile"])
                self.assertFalse(result["misses"])
                self.assertFalse(any(result["anchor_deviations"].values()))
                self.assertEqual(result["nominal_ratio"], 0.90)
                self.assertEqual(result["lot_for_lot_ratio"], BANDS[level].aim / 100)
                self.assertEqual(result["peak_periods"], list(range(2, n + 2)))

    def test_exact_capacity_test(self):
        tiny = instance([[2, 2, 2, 1, 1], [1] * 5, [1] * 5], [4] * 5, [1] * 3)
        fortyfive = instance([[9] * 5], [10] * 5, [1])
        for j, lo, hi, minimum, expected in [
            (tiny, 20, 20, 25, "no"),
            (fortyfive, 50, 50, 50, "yes"),
            ({**fortyfive, "setup_time": [2]}, 50, 50, 51, "no"),
            (instance([[1]], [1], [1]), 2, 1, 2, "no"),
            (fixture(), 1484, 1516, 1408, "yes"),
        ]:
            m = target_test(j, version=VERSION)
            self.assertEqual(m["capacity_interval"], [lo, hi])
            self.assertEqual(m["minimum_capacity"], minimum)
            self.assertAlmostEqual(independent_minimum(j), minimum)
            self.assertEqual(m["target_possible"], expected)
        self.assertEqual(metrics(tiny)["maximum_nominal_ratio"], 0.72)
        self.assertIn("Empty", target_test(instance([[1]], [1], [1]), version=VERSION)["reason"])
        for update in (
            {"setup_time": [0.5]},
            {"production_time": [0.5]},
            {"initial_inventory": [1]},
            {"demand": [[9, 9, 0, 9, 9]]},
        ):
            result = target_test({**fortyfive, **update}, version=VERSION)
            self.assertEqual(result["target_possible"], "unknown")
            self.assertTrue(result["reason"])
        self.assertEqual(target_test(tiny, version="legacy")["target_possible"], "unknown")

    def test_exact_bands_and_gaps(self):
        for w in (89, 91):
            j = instance([[w]], [100], [9])
            self.assertTrue(measure(j, products=3, periods=5, pressure="low")["nominal_hit"])
            lo, hi = target_test(j, version=VERSION)["capacity_interval"]
            self.assertTrue(lo <= 100 <= hi)
        j = fixture()
        for pct, expected in [
            (95, "low"),
            (100, "low"),
            (105, "medium"),
            (110, "medium"),
            (115, "high"),
            (125, "high"),
            (101, "outside"),
            (113, "outside"),
            (125.00001, "outside"),
        ]:
            result = metrics({**j, "setup_time": [1, 1, (pct - 90) * 3 - 2]})
            self.assertEqual(result["realised_pressure"], expected)

    def test_necessary_checks_do_not_prove_feasibility(self):
        j = instance(
            [[12, 42, 38, 102, 63], [57, 38, 32, 42, 12], [23, 17, 52, 62, 20]],
            [129, 94, 137, 213, 107],
            [5, 9, 9],
        )
        r = metrics(j)
        self.assertEqual(
            (r["workload"], r["capacity"], r["nominal_ratio"], r["lot_for_lot_ratio"]),
            (612, 680, 0.9, 727 / 680),
        )
        self.assertIsNone(r["first_negative_period"])
        for cap, expected in [
            (j["capacity"], GRB.INFEASIBLE),
            ([189, 94, 137, 213, 47], GRB.OPTIMAL),
        ]:
            with solver.build_model({**j, "capacity": cap})[0] as model:
                model.Params.OutputFlag = 0
                model.Params.DualReductions = 0
                model.optimize()
                self.assertEqual(model.Status, expected)

    def test_schedule(self):
        rows = plan("a")
        self.assertEqual(len(rows), 27)
        self.assertEqual(len(plan("b", "main")), 180)
        self.assertEqual(rows, plan("a"))
        self.assertNotEqual([r["periods"] for r in rows], [r["periods"] for r in plan("a", seed=3)])
        for k in range(3):
            block = rows[k * 9 : k * 9 + 9]
            self.assertEqual(
                {(r["products"], r["periods"], r["controlled"].pressure) for r in block},
                {(n, t, b) for (n, t), b in product(SIZES, BANDS)},
            )
            self.assertEqual({r["controlled"].replicate for r in block}, {k + 1})


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(
            patch.multiple(paths, INSTANCES_DIR=self.base / "instances", IIS_DIR=self.base / "iis")
        )
        self.enterContext(
            patch.multiple(
                history,
                INSTANCES_DIR=paths.INSTANCES_DIR,
                RESULTS_FILE=self.base / "history/results.csv",
                EVENTS_FILE=self.base / "history/events.jsonl",
            )
        )
        self.enterContext(patch.object(studio, "connection", return_value={"online": True}))
        self.client = self.enterContext(patch("openai.OpenAI"))
        self.call = self.client.return_value.__enter__.return_value.chat.completions.create
        self.options = {
            "action": "generate",
            "mode": "controlled",
            "products": 3,
            "periods": 5,
            "series": "study",
            "pressure": "medium",
            "model": llm.LLM_MODEL,
        }

    def reply(self, j, finish="stop"):
        msg = SimpleNamespace(content=j if isinstance(j, str) else json.dumps(j))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=msg, finish_reason=finish)], model=llm.LLM_MODEL
        )

    def run_one(self, **changes):
        studio.run_experiment({**self.options, **changes}, lambda **x: None)

    def test_preview_payload_and_repair_isolation(self):
        for invalid in [
            {"mode": "bad"},
            {"prompt": "extra"},
            {"products": True},
            {"periods": False},
            {"products": 3.0},
            {"periods": 30},
            {"seed": True},
            {"seed": 1.5},
            {"replicate": True},
            {"replicate": 4},
            {"pressure": 1},
            {"pressure": "higher"},
            {"series": " "},
            {"phase": "test"},
        ]:
            with self.assertRaises((ValueError, TypeError)):
                studio.generation_options({**self.options, **invalid})
        j = fixture()
        j.update(capacity=[1] * 5, setup_time=[0.5] * 3)
        self.call.return_value = self.reply(j)
        preview = generation.generation_prompt(**studio.generation_options(self.options))
        self.run_one()
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.client.call_args.kwargs["max_retries"], 0)
        sent = self.call.call_args.kwargs
        self.assertEqual(sent["messages"][1]["content"], preview)
        self.assertEqual(
            (sent["temperature"], sent["max_tokens"]), (0.6, llm.GENERATION_MAX_TOKENS)
        )
        p = paths.latest_version()
        self.assertEqual(json.loads(p.read_bytes()), j)
        row = studio.state()["rows"][0]
        self.assertEqual(row["feasibility"], "Pending")
        self.assertFalse(row["metrics"]["in_profile"])
        self.assertEqual(row["metrics"]["target_possible"], "unknown")
        self.assertEqual(row["metrics"]["first_negative_period"], 1)
        self.assertEqual(
            generation_rows()[0]["prompt_sha256"], hashlib.sha256(preview.encode()).hexdigest()
        )
        solver.solve_instance(p)
        raw = paths.iis_path_for(p).read_text()
        self.call.return_value = self.reply(fixture() | {"setup_time": [0.5] * 3})
        repair_module.repair_instance(p)
        repair = self.call.call_args.kwargs
        self.assertEqual(
            repair["messages"][1]["content"], repair_module.repair_prompt(j, raw, 1350, 5, 270)
        )
        self.assertEqual(repair["max_tokens"], llm.REPAIR_MAX_TOKENS)
        self.assertNotIn("max_retries", self.client.call_args.kwargs)
        self.assertEqual(len(generation_rows()), 1)
        self.assertNotIn(
            "design", next(e for e in history._events() if e["stage"] == "repair_finished")
        )

    def test_failed_slots_duplicate_hashes_and_outcomes(self):
        j = fixture()
        self.call.side_effect = [
            ConnectionError(),
            self.reply("bad"),
            self.reply({}),
            self.reply(j, "length"),
            KeyboardInterrupt(),
            self.reply(j),
            self.reply(j),
            self.reply({**j, "holding_cost": [2] * 3}),
        ]
        for k, error in enumerate(
            [ConnectionError, ValueError, ValueError, ValueError, KeyboardInterrupt]
        ):
            with self.assertRaises(error):
                self.run_one(pressure="low" if k < 3 else "high", replicate=k % 3 + 1)
        self.assertFalse(list(paths.candidate_files()))
        for i in range(1, 4):
            self.run_one(replicate=i, generation="high" if i == 3 else "low")
        self.assertEqual(self.call.call_count, 8)
        with self.assertRaisesRegex(ValueError, "already started"):
            self.run_one()
        with self.assertRaisesRegex(ValueError, "fresh series"):
            self.run_one(seed=42)
        events = list(history._events())
        events.extend(
            [
                events[-1],
                {"stage": "generation_started", "operation_id": "old"},
                {
                    **events[0],
                    "operation_id": "incomplete",
                    "design": {**events[0]["design"], "replicate": 3, "pressure": "high"},
                },
            ]
        )
        results = history.load_results()
        self.assertEqual(results[0]["filename"], events[1]["filename"])
        for r, state in zip(results, ["Infeasible", "Infeasible", "Undetermined"]):
            r["feasibility"] = state
        rows = generation_rows(events, results)
        c = counts(rows)
        self.assertEqual(c["requests"], 9)
        for key in [
            "transport_error",
            "truncated",
            "invalid_json",
            "validation_error",
            "interrupted",
            "started_only",
        ]:
            self.assertEqual(c["outcomes"][key], 1)
        self.assertEqual(c["outcomes"]["saved"], 3)
        self.assertTrue(all(r["state"] is None for r in rows[:5]))
        self.assertEqual((c["exact_unique"], c["physical_unique"], c["eligible"]), (2, 1, 1))
        self.assertEqual(c["conflicts"]["later", "yes"], 2)
        results[0]["input_sha256"] = input_digest({})
        self.assertEqual(generation_rows(events, results)[5]["state"], "Missing")
        self.assertIn("Mixed settings", summary_markdown())

    def test_read_only_and_failed_plan_advance(self):
        schedule = plan("study")
        row = next_request("study", llm.LLM_MODEL)
        self.assertEqual(row, schedule[0])
        self.assertIn("0/27", summary_markdown("study", llm.LLM_MODEL))
        self.assertEqual(list(self.base.iterdir()), [])
        self.call.side_effect = ConnectionError()
        with self.assertRaises(ConnectionError):
            generation.generate_instance(**row)
        before = history.EVENTS_FILE.read_bytes()
        with patch.object(solver, "recover_results", side_effect=AssertionError):
            summary_markdown()
            generation.generation_prompt(**row)
            self.assertEqual(next_request("study", llm.LLM_MODEL), schedule[1])
            self.assertEqual(next_request("study", "other"), row)
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(history.EVENTS_FILE.read_bytes(), before)

    def test_strict_identity_and_diagnostic_buckets(self):
        original = fixture()
        cases = [
            (original, "later", "yes"),
            ({**original, "capacity": [1] * 5}, "first", "yes"),
            ({**original, "setup_time": [0.5] * 3, "capacity": [1000] * 5}, "passes", "unknown"),
            (instance([[1] * 5] * 3, [1] * 5, [1] * 3), "first", "no"),
        ]
        rows = []
        for j, _, _ in cases:
            rows.append({"outcome": "saved", "state": "Infeasible", "metrics": metrics(j)})
        report = counts(rows)
        for _, reason, possible in cases:
            self.assertEqual(report["conflicts"][reason, possible], 1)
        self.assertEqual(report["eligible"], 1)
        self.assertEqual(metrics(cases[-1][0])["duplicate_rows"], 2)
        self.assertEqual(metrics(cases[-1][0])["peak_periods"], [1, 1, 1])
        self.assertEqual(metrics(cases[-1][0])["capacity_cv"], 0)
        self.assertEqual(metrics(cases[-1][0])["overloaded_periods"], 5)
        for state in ("Pending", "Feasible", "Infeasible", "Undetermined"):
            self.assertEqual(counts([{**rows[0], "state": state}])["states"][state], 1)

    def test_example_stays_in_sync(self):
        design = Controlled("example", "high")
        preview = generation.generation_prompt(6, 15, controlled=design)
        path = Path(__file__).resolve().parents[1] / "docs" / "baseline" / "controlled-v1-6x15-high.txt"
        self.assertEqual(preview, path.read_text())
        self.assertEqual(0, self.call.call_count)
