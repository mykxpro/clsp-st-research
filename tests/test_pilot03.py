"""Pilot 03 tests never contact MLX or change any production candidate."""

import io
import json
import unittest
from contextlib import redirect_stdout
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from clsp.pilot03 import analysis as stats
from clsp.pilot03 import design as d
from clsp.pilot03 import solver
from clsp.pilot03.__main__ import run_paired
from clsp.pilot03.api import dispatch, view, web
from clsp.pilot03.study import Study, current, historical


def fixture(n=3, t=5):
    return {
        "num_products": n,
        "num_periods": t,
        "demand": [[15] * t for _ in range(n)],
        "capacity": [1] * t,
        "production_time": [1] * n,
        "setup_time": [1] * n,
        "setup_cost": [50] * n,
        "holding_cost": [1] * n,
        "initial_inventory": [0] * n,
    }


def response(content, finish="stop"):
    msg = SimpleNamespace(content=content if type(content) == str else json.dumps(content))
    return SimpleNamespace(
        choices=[SimpleNamespace(message=msg, finish_reason=finish)],
        model=d.MODEL,
        id="mock-1",
        usage=SimpleNamespace(prompt_tokens=432, completion_tokens=12, total_tokens=444),
    )


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.client = self.enterContext(patch("openai.OpenAI"))
        self.api = self.client.return_value.__enter__.return_value.chat.completions.create

    def study(self):
        return Study("fake", "formal", size=(3, 5), replications=1, root=self.root)

    def start(self):
        s = self.study()
        self.api.return_value = response(fixture())
        s.generate("g001")
        r = s.solve("g001")
        self.assertTrue(r["minimal"])
        return s

    def test_schedules_freeze_and_dry_run(self):
        self.assertEqual(len(d.schedule()), 18)
        for reps in (50, 30, 4):
            rows = d.schedule("formal", size=(6, 15), replications=None if reps == 50 else reps)
            self.assertEqual(len(rows), 3 * reps)
            for i in range(reps):
                self.assertEqual({r["label"] for r in rows[i * 3 : i * 3 + 3]}, set(d.BODIES))
            for key in d.BODIES:
                self.assertEqual(len({r["sha256"] for r in rows if r["label"] == key}), 1)
                self.assertEqual(sum(r["label"] == key for r in rows), reps)
        for v in (0, -1, False, 1.5):
            with self.assertRaises(ValueError):
                d.schedule("formal", size=(3, 5), replications=v)
        with self.assertRaises(ValueError):
            d.schedule(replications=4)
        st = self.study()
        for a in ("view", "plan", "report"):
            dispatch(st, a)
        self.api.assert_not_called()
        self.assertFalse(st.folder.exists())
        self.start()
        with self.assertRaises(ValueError):
            Study("fake", "formal", size=(3, 5), replications=50, root=self.root)

    def test_formal_reporting_uses_frozen_denominators(self):
        for count in (None, 7):
            s = Study("synthetic", "formal", size=(6, 15), replications=count, root=self.root)
            n = count or 50
            rows = stats.case_rows(s, s.read())
            report = stats.summary(s, rows)
            self.assertEqual(report["generation_total"]["planned"], 3 * n)
            self.assertIsNone(report["generation_total"]["joint_per_request"])
            self.assertNotIn("generation_exploratory", report)
            for row in rows["generation"]:
                row.update(request_id=row["case"], outcome="invalid_json")
                if row["replicate"] == 1:
                    row.update(
                        outcome="saved",
                        valid_json=True,
                        status="feasible",
                        utilisation_pct=90,
                        target=True,
                        first_margin=2,
                        physical=row["case"],
                    )
            report = stats.summary(s, rows)
            self.assertEqual(report["generation_exploratory"]["table"], [[1, n - 1]] * 3)
            self.assertEqual(report["generation_total"]["started"], 3 * n)
            for group in report["generation"].values():
                self.assertEqual(group["started"], n)
                self.assertEqual(group["joint_per_request"], 1 / n)
            rows["generation"][0]["model_mismatch"] = True
            self.assertNotIn("generation_exploratory", stats.summary(s, rows))
            self.assertFalse(s.folder.exists())
        self.api.assert_not_called()

    def test_payload_isolation_and_fresh_history(self):
        s = self.start()
        self.assertEqual(
            self.api.call_args.kwargs["messages"][1]["content"], s.preview("g001")["prompt"]
        )
        sent = self.api.call_args.kwargs
        self.assertEqual(sent["extra_body"]["chat_template_kwargs"], {"reasoning_effort": "low"})
        self.assertEqual((sent["temperature"], sent["max_tokens"]), (0.6, 8192))
        s.reference("g001")
        prompts = []
        self.api.return_value = response({"capacity": [1] * 5})
        for arm in "ABC":
            p = s.preview("g001", arm)
            record = s.repair("g001", arm, 1)
            sent = self.api.call_args.kwargs
            self.assertEqual(
                sent["messages"],
                [
                    {"role": "system", "content": p["system"]},
                    {"role": "user", "content": p["prompt"]},
                ],
            )
            self.assertEqual(
                sent["extra_body"]["chat_template_kwargs"], {"reasoning_effort": "low"}
            )
            self.assertEqual(self.client.call_args.kwargs["max_retries"], 0)
            self.assertEqual(record["prompt_tokens"], 432)
            self.assertEqual(record["outcome"], "unchanged")
            prompts.append(p["prompt"])
        a, b, c = prompts
        self.assertEqual(len({v.split("Solver feedback:")[0] for v in prompts}), 1)
        self.assertNotIn("IIS", a)
        self.assertNotIn("Deficit", b)
        self.assertIn("Deficit", c)
        raw = next(s.iis.glob("*.ilp")).read_text()
        self.assertIn(raw, b)
        self.assertIn(raw, c)
        self.assertNotIn("distortion", c)
        self.assertIn("Earlier attempts in this branch: []", b)
        self.assertIn("unchanged", self.study().preview("g001", "A")["prompt"])

    def test_duplicate_invalid_length_and_ceiling(self):
        s = self.start()
        self.api.side_effect = [
            response("malformed"),
            response("partial", "length"),
            response({"capacity": [1] * 5}),
        ]
        for i, k in enumerate(["invalid", "truncated", "unchanged"], 1):
            self.assertEqual(self.study().repair("g001", "A", i)["outcome"], k)
        with self.assertRaises(ValueError):
            s.repair("g001", "A", 4)
        self.assertEqual(self.api.call_count, 4)
        self.assertEqual(len(s.read()["cases"]["g001"]["branches"]["B"]["calls"]), 0)
        self.api.side_effect = [response({"capacity": [2] * 5}), response({"capacity": [1] * 5})]
        r = s.repair("g001", "B", 1)
        self.assertEqual(r["outcome"], "infeasible")
        self.assertNotEqual(r["input_solve"], r["result_solve"])
        self.assertIn(
            "Current capacities used for this diagnosis: [2,2,2,2,2]",
            s.preview("g001", "B")["prompt"],
        )
        self.assertEqual(s.repair("g001", "B", 2)["outcome"], "repeat")
        self.assertEqual(s.read()["cases"]["g001"]["original"], fixture())

    def test_swapped_iis_and_recovery(self):
        s = self.start()
        self.api.return_value = response({"capacity": [2] * 5})
        r = s.repair("g001", "C", 1)
        changed = s.iis / (r["result_solve"] + ".ilp")
        changed.write_bytes((s.iis / (r["input_solve"] + ".ilp")).read_bytes())
        with self.assertRaises(ValueError):
            s.repair("g001", "C", 2)
        self.assertEqual(self.api.call_count, 2)
        self.assertEqual(view(s, "g001", "C")["error"], "IIS digest mismatch")
        s.recover("g001", "C", "test stale file")
        self.assertIsNone(view(s, "g001", "C")["error"])
        c = s.read()["cases"]["g001"]
        self.assertEqual(len(c["branches"]["C"]["calls"]), 1)
        original = c["solves"][c["initial"]]
        for field in ("model_version", "input_digest", "minimal"):
            with self.assertRaises(ValueError):
                solver.verified_iis(fixture(), {**original, field: False}, s.iis)

    def test_transport_interruption_and_lock(self):
        s = self.start()
        self.api.side_effect = [TimeoutError(), KeyboardInterrupt()]
        with s.lock(), self.assertRaises(RuntimeError):
            self.study().repair("g001", "A", 1)
        for i, out in enumerate(("transport_error", "interrupted"), 1):
            self.assertEqual(s.repair("g001", "A", i)["outcome"], out)
            with self.assertRaises(ValueError):
                s.repair("g001", "A", i + 1)
            s.recover("g001", "A", "Reserve the uncertain call")
        self.assertEqual(self.api.call_count, 3)
        self.assertEqual(len(s.read()["recoveries"]), 2)

    def test_off_target_and_solver_recovery(self):
        s = self.start()
        self.api.return_value = response({"capacity": [100] * 5})
        with patch.object(
            solver, "solve", return_value={"status": "unresolved", "solve_id": "unknown"}
        ):
            self.assertEqual(s.repair("g001", "A", 1)["outcome"], "solver_unresolved")
        with self.assertRaises(ValueError):
            s.repair("g001", "A", 2)
        s.recover("g001", "A", "Recheck solve only")
        self.assertEqual(self.api.call_count, 2)
        with self.assertRaises(ValueError):
            s.repair("g001", "A", 2)
        r = next(r for r in view(s, "g001")["outcomes"] if r["arm"] == "A")
        self.assertTrue(r["recovered"])
        self.assertFalse(r["joint"])
        self.assertEqual(len(list(s.iis.glob("*.ilp"))), 1)
        c = s.read()["cases"]["g001"]
        plan = current(c, c["branches"]["A"])["plan"]
        plan["production"][0][0] += 1
        with self.assertRaises(ValueError):
            solver.audit(d.candidate(fixture(), [100] * 5), plan)

    def test_paired_cli_stops_on_interrupt_then_resumes_in_order(self):
        s = self.start()
        self.api.side_effect = [KeyboardInterrupt()]
        order = s.slots["g001"]["order"]
        run_paired(s, "g001")
        run_paired(self.study(), "g001")
        self.assertEqual(self.api.call_count, 2)
        s.recover("g001", order[0], "Stop after interruption")
        self.api.side_effect = None
        self.api.return_value = response({"capacity": [50] * 5})
        run_paired(self.study(), "g001")
        self.assertEqual(self.api.call_count, 5)
        rows = view(s, "g001")["outcomes"]
        self.assertEqual([r["arm"] for r in rows], order)
        self.assertEqual([r["calls"] for r in rows], [2, 1, 1])
        self.assertTrue(all(r["joint"] for r in rows))
        run_paired(self.study(), "g001")
        self.assertEqual(self.api.call_count, 5)

    def test_invalid_vector_is_retained_without_leaking_extra_text(self):
        s = self.start()
        self.api.return_value = response({"capacity": [50] * 5, "extra": "do not echo"})
        r = s.repair("g001", "C", 1)
        self.assertEqual(r["outcome"], "invalid")
        prompt = s.preview("g001", "C")["prompt"]
        self.assertIn("invalid_vector", prompt)
        self.assertNotIn("do not echo", prompt)
        self.api.return_value = response({"capacity": [50] * 5})
        self.assertEqual(s.repair("g001", "C", 2)["outcome"], "feasible")
        self.assertEqual(
            next(x for x in view(s, "g001")["outcomes"] if x["arm"] == "C")["valid"], 1
        )

    def test_historical_manifest_and_fixed_setup_link(self):
        before = {
            p: p.read_bytes()
            for p in (Path(__file__).resolve().parents[1] / "outputs").rglob("*")
            if p.is_file()
        }
        s = Study(root=self.root)
        if any("error" in row for row in s.slots.values()):
            self.skipTest("Historical inputs unavailable")
        self.assertEqual(s.spec["historical_call_ceiling"], 63)
        self.assertEqual(len({tuple(b) for row in s.slots.values() for b in row["branches"]}), 21)
        s.solve("005")
        s.reference("005")
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.api.assert_not_called()
        for cap in (1, 50):
            model, _, _, setup = solver.build_model(d.candidate(fixture(), [cap] * 5))
            with model:
                model.update()
                link = model.getConstrByName("setup_link_0_0")
                self.assertEqual(model.getCoeff(link, setup[0, 0]), -(cap - 1))

    def test_web_formal_preview_confirmation_and_freeze(self):
        self.enterContext(patch("clsp.pilot03.study.ROOT", self.root))
        settings = {"study": "formal-web", "kind": "formal", "size": "3x5"}
        preview = web(settings)
        self.assertEqual(preview["summary"]["generation_by_size"]["3x5"]["planned"], 150)
        self.assertFalse(preview["started"])
        submit = {**settings, "action": "generate", "case": "g001"}
        for bad in (
            submit,
            {**settings, "action": "export"},
            {**settings, "replications": 0},
            {**settings, "size": "6x30"},
            {**settings, "kind": "pilot"},
            {**submit, "replications": 5, "confirmed_design": preview["design_id"]},
        ):
            with self.assertRaises(ValueError):
                web(bad)
        self.api.assert_not_called()
        self.assertFalse(any(self.root.iterdir()))
        self.api.return_value = response(fixture())
        web({**submit, "confirmed_design": preview["design_id"]})
        v = web(settings)
        self.assertTrue(v["started"])
        self.assertEqual((v["resume"], v["next"]), ("g001", "g002"))
        for bad in (submit, {**settings, "replications": 7}, {**settings, "size": "6x15"}):
            with self.assertRaises(ValueError):
                web(bad)
        self.assertEqual(self.api.call_count, 1)

    def test_web_formal_case_and_dashboard(self):
        self.enterContext(patch("clsp.pilot03.study.ROOT", self.root))
        self.start()
        cfg = {"study": "fake", "kind": "formal", "size": "3x5", "replications": 1}
        v = web(cfg)
        self.assertEqual(v["status"], "infeasible")
        self.assertEqual(len(v["outcomes"]), 3)
        self.assertEqual(v["original_capacity"], [1] * 5)
        first = v["active"]
        self.api.return_value = response({"capacity": [50] * 5})
        for arm in v["slots"][0]["order"]:
            web({**cfg, "case": "g001", "action": "repair", "arm": arm, "attempt": 1})
        v = web(cfg)
        self.assertEqual(len(v["attempts"]), 3)
        self.assertEqual(v["attempts"][0]["proposal"], [50] * 5)
        self.assertTrue(v["slots"][0]["repairs"][first]["joint"])
        self.assertEqual(v["resume"], "g001")
        web({**cfg, "case": "g001", "action": "reference"})
        v = web(cfg)
        self.assertIsNone(v["resume"])
        self.assertEqual(v["case"], "g002")
        web({**cfg, "action": "export"})
        self.assertTrue((self.root / "fake" / "exports" / "summary.json").is_file())
        self.assertEqual(self.api.call_count, 4)

    def test_domain_and_exact_math(self):
        for bad in ([1] * 4, [1.0] * 5, [0] * 5, [True] * 5, [-1] * 5, "11111"):
            with self.assertRaises(ValueError):
                d.parse_capacity(fixture(), json.dumps({"capacity": bad}))
        for bad in [
            '{"capacity":[1,1,1,1,1],"demand":[]}',
            '{"capacity":[],"capacity":[1,1,1,1,1]}',
        ]:
            with self.assertRaises(ValueError):
                d.parse_capacity(fixture(), bad)
        self.assertEqual(d.interval(Fraction("45.50"), 5), (50, 51))
        a = fixture()
        a["demand"] = [[2, 2, 2, 1, 1], [1] * 5, [1] * 5]
        self.assertEqual(d.interval(Fraction(18), 5), (20, 20))
        self.assertEqual(solver.reference(a, self.root)["status"], "impossible")
        a["initial_inventory"][0] = 1
        with self.assertRaises(ValueError):
            d.diagnostics(a, "IIS")

    def test_generation_only_and_denominators(self):
        s = Study("pilot", "pilot", root=self.root)

        def example(key):
            row = s.slots[key]
            return fixture(row["products"], row["periods"])

        self.api.side_effect = [
            response("x"),
            response({"a": 2}),
            response("x", "length"),
            response(example("g004")),
        ]
        for i in range(1, 5):
            s.generate(f"g{i:03}")
        with self.assertRaises(ValueError):
            s.generate("g004")
        s.solve("g004")
        report = stats.export(s)
        self.assertEqual(len(list((s.folder / "exports").glob("*.csv"))), 4)
        g = report["generation_total"]
        self.assertEqual(
            (g["planned"], g["started"], g["structural"], g["valid_json"], g["solved"]),
            (18, 4, 1, 2, 1),
        )
        self.assertEqual(g["token_limit_rate"], 0.25)
        self.assertEqual([x["planned"] for x in report["generation_by_size"].values()], [9, 9])
        self.assertEqual(sum(x["started"] for x in report["generation_by_size"].values()), 4)
        self.assertEqual(g["within_ranges"], 0)
        self.assertEqual(view(s, "g004")["outcomes"], [])
        self.assertNotIn("generation_exploratory", report)

    def test_paired_statistics_and_dedup(self):
        s = self.start()
        for i in ("g002", "g003"):
            s.generate(i)
            s.solve(i)
        for key in s.slots:
            for arm in d.ARMS:
                self.api.return_value = response({"capacity": [50] * 5})
                s.repair(key, arm, 1)
        report = stats.export(s)
        self.assertEqual(report["rq3_representatives"]["C-A"]["n"], 1)
        self.assertEqual(report["all_request_pairs"]["C-A"]["n"], 3)
        self.assertEqual(report["generation_exploratory"]["fisher_exact_p"], 1)
        self.assertEqual(stats.mcnemar(5, 0), 0.0625)
        self.assertEqual(stats.holm(0.04, 0.01), (0.04, 0.02))
        self.assertAlmostEqual(stats.fisher3([[2, 0], [0, 2], [0, 2]]), 0.2)
        self.assertAlmostEqual(stats.wilson(0, 10)[1], 0.27753, places=4)
        self.assertEqual(report["rq3_representatives"]["C-A"]["both_joint"], 1)

    def test_verified_local_cases(self):
        rows = {r["case"]: r for r in historical()}
        if any("error" in rows[k] for k in ("005", "008")):
            self.skipTest("Historical inputs unavailable")
        s = Study(root=self.root)
        for k in ("005", "008"):
            s.solve(k)
        a = s.read()["cases"]["005"]
        self.assertEqual(a["metrics"]["first_margin"], -1)
        self.assertAlmostEqual(s.reference("005")["distortion"], 10 / 52)
        self.api.return_value = response({"capacity": [62, 55, 52, 47, 46]})
        self.assertEqual(s.repair("005", "B", 1)["outcome"], "feasible")
        r = next(r for r in view(s, "005")["outcomes"] if r["arm"] == "B")
        self.assertTrue(r["joint"])
        self.assertAlmostEqual(r["excess_pp"], 0)
        self.assertIn("360 production + 21 setups = 381", s.preview("008", "C")["prompt"])
        self.assertNotIn("exact_p", view(s, "005")["summary"]["rq3_representatives"]["C-A"])
