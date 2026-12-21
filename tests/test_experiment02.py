"""Protocol v3 acceptance. All assignments are synthetic. No network or real run roots."""

import copy
import io
import json
import random
import tempfile
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stderr
from decimal import Decimal
from fractions import Fraction
from itertools import permutations
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from clsp.experiment02 import design as d
from clsp.experiment02 import engine, frame, journal, report, solver
from clsp.experiment02.__main__ import parser
from clsp.experiment02.fixtures import fixtures, shadow
from clsp.experiment02.forecast import pilot, scenarios
from clsp.experiment02.inference import Local, decode_reply, telemetry
from clsp.experiment02.offline import evidence
from clsp.experiment02.originality import assign, credits, distance, fingerprints
from clsp.experiment02.parse import assess
from clsp.experiment02.quality import benchmark, dispersion, features
from clsp.experiment02.statistics import analyse, bounds, holm, ratio_interval, tail

GROUPS = ["M" + g[1:] for g in d.GRID]
G = "M11117"
SEEDS = d.seeds("unit")


def case(g=G):
    return shadow(g, random.Random(42))[0]


def example():
    return json.loads(d.instance(case()))


def flags(a):
    return assess(G, json.dumps(a))[0]


class Design(unittest.TestCase):
    def test_source(self):
        if not frame.AUDIT.exists():
            self.skipTest("local archive absent")
        history, info = frame.load()
        self.assertEqual(
            (len(history), info["records"], info["assignment_ties"], info["pairs"]),
            (108, 540, 85, 1080),
        )
        eng, proof = fixtures(history)
        self.assertEqual(len(proof), 9)
        self.assertEqual(
            len(
                {
                    d.digest(d.messages(g, k, a[0]))
                    for g, a in eng.items()
                    for k in "ABC"
                }
            ),
            27,
        )
        self.assertEqual(
            [d.factors(g)["capacity"] for g in eng],
            [1266, 1172, 1354, 2658, 2350, 1998, 3996, 3351, 3147],
        )
        self.assertEqual(d.factors(G)["capacity"], 1332)

    def test_source_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "test0401" / "datam"
            p.parent.mkdir()
            p.write_bytes(b"ok")
            h = {"test0401/datam": d.sha(b"ok")}
            frame.verify_tree(root, h)
            for x in [
                {"test0402/datam": d.sha(b"ok")},
                {"test0401/datab": d.sha(b"ok")},
                {"test0401/datam": "wrong"},
            ]:
                self.assertRaises(ValueError, frame.verify_tree, root, x)
            p.write_bytes(b"changed")
            self.assertRaises(ValueError, frame.verify_tree, root, h)
            p.unlink()
            self.assertRaises(ValueError, frame.verify_tree, root, h)

    def test_corrupt_suffix_and_duplicate(self):
        if not frame.AUDIT.exists():
            self.skipTest("local archive absent")
        from audits.trigeiro import source

        m = source.design(source.mapping())
        for wrong in ("X11117b", "X11117x"):
            with patch.object(source, "design", return_value=dict(m, test0401=wrong)):
                self.assertRaises(ValueError, frame.load, False)

    def test_render(self):
        self.assertEqual(
            d.sha(d.SYSTEM),
            "5dafa0ab6d4552fbc3a74f016afceb58e180e78da29831918c9aeea2566e4aed",
        )
        for g in GROUPS:
            ref = case(g)
            lit = d.instance(ref)
            self.assertNotIn(" ", lit)
            self.assertEqual(list(json.loads(lit)), d.KEYS)
            a, b, c = [d.messages(g, k, ref)[1]["content"] for k in "ABC"]
            self.assertNotIn("{", a)
            self.assertNotIn(g, c)
            self.assertEqual(
                a, b.replace(d.EXAMPLE.format(REFERENCE_JSON=lit) + "\n\n", "")
            )
            self.assertEqual(b, c.replace(d.ORIGINALITY + "\n\n", ""))
            self.assertIn("1 period." if g[3] == "1" else " periods.", a)
            self.assertEqual(c, c.strip())
        self.assertEqual(
            set(d.SAMPLING),
            {"model", "temperature", "max_tokens", "chat_template_kwargs"},
        )

    def test_schedule(self):
        a = d.schedule("mock", GROUPS, SEEDS)
        self.assertEqual(a, d.schedule("mock", GROUPS, SEEDS))
        self.assertEqual(len({s["slot"] for s in a}), 2268)
        self.assertEqual(set(Counter((s["arm"], s["n"]) for s in a).values()), {252})
        for i in range(0, 2268, 3):
            self.assertEqual({s["arm"] for s in a[i : i + 3]}, set("ABC"))
            self.assertEqual(len({s["block"] for s in a[i : i + 3]}), 1)
        b = d.schedule("mock", GROUPS, dict(SEEDS, sampling=12))
        self.assertEqual([s["slot"] for s in b], [s["slot"] for s in a])
        self.assertNotEqual(b, a)
        f = {g: [case(g)] * 5 for g in GROUPS}
        plan = journal.layout("mock", f, "unit", {})
        self.assertEqual(
            plan["assignment"], d.labels(GROUPS, SEEDS["formal_reference"])
        )
        for g in GROUPS:
            self.assertEqual(
                len({plan["prompts"][s["slot"]] for s in a if s["g"] == g}), 3
            )

    def test_waves(self):
        z = d.schedule("pilot", d.PILOT, SEEDS)
        self.assertEqual(len(z), 54)
        self.assertEqual(len({r["block"] for r in z}), 18)
        self.assertEqual(
            set(Counter((r["wave"], r["arm"], r["n"]) for r in z).values()), {3}
        )
        self.assertRaises(ValueError, d.schedule, "formal", GROUPS, SEEDS)
        self.assertNotEqual(journal.path("pilot", "unit"), journal.path("mock", "unit"))
        self.assertRaises(ValueError, journal.path, "formal", "../test")

    def test_switches(self):
        for args in [
            "",
            "formal run a",
            "pilot run a --execute-formal",
            "references run a",
            "pilot calibrate-solver",
            "formal freeze a",
        ]:
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser().parse_args(args.split())
        self.assertRaises(ValueError, journal.create, "formal", "unit")


class Parser(unittest.TestCase):
    def test_valid(self):
        a = example()
        a["num_products"] = 10.0
        self.assertTrue(flags(dict(reversed(list(a.items()))))["spec_ok"])
        self.assertTrue(flags(a)["model_ready"])
        f, _, _z = assess(G, json.dumps(a), "length")
        self.assertFalse(f["delivery_ok"])
        self.assertTrue(f["demand_scorable"] and f["model_ready"])
        self.assertIsNone(assess(G, None, None, "timeout")[0]["verified_feasible"])

    def test_hard_domains(self):
        a = example()
        a["demand"][0][:4] = [75, 124, 75, 0]
        self.assertTrue(flags(a)["spec_ok"])
        for x in (0, 74, 125, 75.0001):
            a["demand"][0][4] = x
            self.assertFalse(flags(a)["spec_ok"])
        for k, v in [
            ("capacity", 1331),
            ("capacity", 1333),
            ("holding_cost", 0.99999),
            ("setup_time", 21),
            ("setup_cost", 100),
            ("production_time", 2),
        ]:
            a = example()
            a[k][0] = v
            f = flags(a)
            self.assertTrue(f["model_ready"])
            self.assertFalse(f["spec_ok"])
        g = "M12117"
        a = case(g)
        for v in (0, 199, 200):
            a["demand"][0][5] = v
            self.assertEqual(assess(g, d.instance(a))[0]["spec_ok"], v != 200)
        a["demand"][0] = [0] * 20
        self.assertFalse(assess(g, d.instance(a))[0]["spec_ok"])

    def test_numeric(self):
        for v in (None, True, False, "1", -1, float("inf"), float("nan")):
            a = example()
            a["demand"][0][0] = v
            self.assertFalse(flags(a)["demand_scorable"])
        for k in ("setup_cost", "demand", "capacity"):
            a = example()
            a[k].pop()
            self.assertFalse(flags(a)["model_ready"])
        for k in ("initial_inventory", "production_time", "setup_cost"):
            a = example()
            a[k][0] = -1
            self.assertFalse(flags(a)["model_ready"])
        a = example()
        a["demand"] = list(zip(*a["demand"]))
        self.assertFalse(flags(a)["demand_scorable"])

    def test_wrappers(self):
        s = d.instance(case())
        for t in (
            s + s,
            s + " text",
            s[:-3],
            "~~~json" + s + "~~~",
            "/*" + s,
            "[]",
            "{" * 1000,
            "1e9999",
        ):
            self.assertFalse(assess(G, t)[0]["json_object_ok"])
        for k in ("demand", "setup_time", "other"):
            f = assess(G, '{"' + k + '":0,"' + k + '":0,' + s[1:])[0]
            self.assertFalse(f["structure_ok"])
            self.assertEqual(f["demand_scorable"], k != "demand")
        a = example()
        del a["setup_cost"]
        self.assertTrue(flags(a)["demand_scorable"])
        self.assertFalse(flags(a)["structure_ok"])
        a = example()
        a.update(extra=True)
        self.assertFalse(flags(a)["structure_ok"])
        self.assertTrue(flags(a)["model_ready"])

    def test_envelope(self):
        for r in ({}, None, {"model": d.MODEL, "choices": []}, {"model": "unknown"}):
            self.assertIn("failure", decode_reply(r))
        s = "<|channel|>analysis<|message|>private<|end|><|start|>assistant<|channel|>final<|message|> {} \n<|return|>"
        r = decode_reply(
            dict(
                model=d.MODEL,
                choices=[
                    dict(
                        message=dict(role="assistant", content=s, reasoning="private"),
                        finish_reason="stop",
                    )
                ],
                usage=dict(
                    prompt_tokens=5,
                    completion_tokens=20,
                    total_tokens=25,
                    completion_tokens_details=dict(reasoning_tokens=10),
                ),
            )
        )
        self.assertEqual(r["text"], " {} \n")
        self.assertNotIn("private", d.js(r))
        self.assertEqual(r["total"], 25)
        self.assertFalse(telemetry(r, 5, 2, None)["discrepancy"])
        self.assertTrue(telemetry(r, 4, 0, None)["discrepancy"])
        self.assertIsNone(telemetry({}, 0, 0, None)["ttft"])
        self.assertIsNone(telemetry({}, 0, 0, None)["end_to_end_tps"])


class Kernel(unittest.TestCase):
    def setUp(self):
        self.a = dict(zip(d.KEYS, [1, 2, [[0, 5]], [6, 0], [1], [1], [10], [1], [0]]))
        self.plan = dict(production=[[5, 0]], inventory=[[5, 0]], setup=[[1, 0]])

    def test_solve(self):
        r = solver.solve(self.a, 1)
        self.assertEqual((r["objective"], r["status"]), (15, "optimal"))
        solver.recheck(self.a, r)
        conflict = dict(self.a, capacity=[5, 6], demand=[[5, 0]])
        self.assertEqual(solver.solve(conflict, 1)["status"], "infeasible")
        self.assertEqual(r["check"]["used"], 6)

    def test_status(self):
        for v in (9, 16):
            self.assertEqual(solver.classification(v, 0), "unresolved")
            self.assertEqual(solver.classification(v, 1), "feasible_unproven")
        for v in (4, 5, 12):
            self.assertEqual(solver.classification(v, 0), "solver_error")

    def test_reject(self):
        solver.verify(self.a, self.plan, 15)
        for k, r in [
            ("setup", [0, 0]),
            ("production", [6, 0]),
            ("inventory", [4, 1]),
            ("inventory", [5, 0.1]),
            ("setup", [0.5, 0]),
            ("setup", [1]),
            ("inventory", [5, float("nan")]),
        ]:
            self.assertRaises(
                ValueError, solver.verify, self.a, dict(self.plan, **{k: [r]}), 15
            )
        self.assertRaises(ValueError, solver.verify, self.a, self.plan, 16)
        self.assertRaises(ValueError, solver.verify, self.a, self.plan, 15, 16)
        self.assertRaises(
            ValueError, solver.verify, dict(self.a, capacity=[5, 0]), self.plan, 15
        )

    def test_offline(self):
        a = case()
        r = solver.solve(a, 1)
        before = d.digest(r)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = dict(g=G, input=d.instance(a), policy=dict(cap=1, start=True))
            result = evidence(root, job, [r], True)
            self.assertEqual(d.digest(r), before)
            self.assertNotIn("WorkLimit", result["solve"]["settings"])
            self.assertEqual(
                result,
                evidence(root, job, [r], True, solver=Mock(side_effect=AssertionError)),
            )
            self.assertEqual(benchmark(G, a, r, {})["instance_json"], job["input"])
            self.assertRaises(
                ValueError, benchmark, G, dict(a, capacity=[1] * 20), r, {}
            )


class Scores(unittest.TestCase):
    def test_exact(self):
        rng = random.Random(44)
        for n in range(1, 7):
            cost = [[rng.randrange(10) + 10**31 for j in range(n)] for i in range(n)]
            opts = [
                sum(cost[i][p] for i, p in enumerate(v)) for v in permutations(range(n))
            ]
            best, perm, tied = assign(cost)
            self.assertEqual((best, tied), (min(opts), opts.count(min(opts)) > 1))
            self.assertEqual(best, sum(cost[i][j] for i, j in enumerate(perm)))
        a = [[1, 2], [0, 9]]
        self.assertEqual(distance(a, a[::-1])["d"], "0")
        self.assertNotEqual(distance(a, [r[::-1] for r in a])["d"], "0")
        self.assertTrue(distance(a * 2, a * 2)["assignment_tied"])
        self.assertEqual(distance([[0]], [[0]])["d"], "0")
        self.assertEqual(distance([[Decimal(".1")]], [[Decimal(".2")]])["d"], "1/3")

    def test_ties(self):
        z = credits([".12", ".14", ".20", ".22", ".24"])
        self.assertEqual(Fraction(z["excess"][0]), Fraction(".08"))
        self.assertEqual(z["credits"][0], 60)
        for k in range(2, 6):
            z = credits([0] * k + [1] * (5 - k))
            self.assertEqual(z["credits"][:k], [60 // k] * k)
            self.assertEqual(sum(map(Fraction, z["excess"])), 0)
        self.assertEqual(
            credits([".1", ".10000000000000000000001", 1, 1, 1])["ties"], 1
        )

    def test_fingerprints(self):
        a = example()
        b = copy.deepcopy(a)
        for k in ["demand"] + d.KEYS[4:]:
            b[k].reverse()
        b["setup_cost"][0] += 1

        def fp(x):
            return fingerprints(x, x["demand"])

        self.assertEqual(fp(a)["physical"], fp(b)["physical"])
        self.assertNotEqual(fp(a)["full"], fp(b)["full"])
        b["setup_time"].reverse()
        self.assertNotEqual(fp(a)["physical"], fp(b)["physical"])
        b["demand"] = [[v * 2 for v in r] for r in b["demand"]]
        self.assertEqual(fp(a)["global_scale"], fp(b)["global_scale"])
        b["demand"][0] = [x * 3 for x in b["demand"][0]]
        self.assertEqual(fp(a)["row_scale"], fp(b)["row_scale"])
        self.assertNotEqual(fp(a)["global_scale"], fp(b)["global_scale"])

    def test_statistics(self):
        for v, obs, p in [
            ([[1, -1]] * 3, 3, 0.25),
            ([[336, -84, -84, -84, -84]], 336, 0.2),
            ([[0, 0]], 0, 1),
        ]:
            self.assertEqual(tail(v, obs, 1, True), p)
            self.assertAlmostEqual(tail(v, obs, 1), p, delta=0.005)
            self.assertEqual(tail(v, obs, 1, chunk=637), tail(v, obs, 1))
        self.assertEqual(holm([0.01, 0.03, 0.04]), [0.03, 0.06, 0.06])
        self.assertEqual(holm([0.01, None, None]), [0.03, None, None])
        self.assertEqual(bounds(10, 2, 3), [0.3, 0.5])
        ci = ratio_interval([1, 0], [1, 0], np.array([[0, 0], [1, 1]]))
        self.assertEqual((ci["undefined"], ci["interval"]), (1, [1, 1]))

    def test_empty_and_paired(self):
        z = [
            dict(
                r,
                complete=True,
                qualified=False,
                demand_scorable=False,
                status="skipped",
            )
            for r in d.schedule("mock", GROUPS, SEEDS)
        ]
        self.assertRaises(ValueError, analyse, z, SEEDS, "pilot")
        self.assertRaises(ValueError, analyse, z[:-1], SEEDS, "mock")
        t = analyse(z, SEEDS, "mock")["tests"]
        self.assertEqual(t["H1"]["raw"], 1)
        self.assertIsNone(t["H2"]["raw"])
        self.assertIsNone(t["H3"]["interval"])
        for r in z:
            if r["arm"] == "B":
                r.update(
                    qualified=True, demand_scorable=True, S=1, credits=[60, 0, 0, 0, 0]
                )
            if r["arm"] == "C" and r["round"] == 1:
                r.update(demand_scorable=True, S=0.2, credits=[12] * 5)
        t = analyse(z, SEEDS, "mock")["tests"]
        self.assertEqual(t["H3"]["n"], 108)
        self.assertAlmostEqual(t["H3"]["estimate"], 0.8)
        self.assertEqual(t["H1"]["estimate"], 100)
        self.assertTrue(t["H2"]["support"])

    def test_quality(self):
        a = case()
        f = features(a["demand"], a)
        self.assertLessEqual(f["capped"], f["eoq"])
        self.assertEqual(f["early_zero"], 0.5)
        self.assertEqual(scenarios()["offline_hours"]["100"]["300"], 189)
        self.assertIsNone(
            pilot([], dict(free=2, with_backup=1))[0]["projected"]["0"]["elapsed"]
        )
        z = [
            dict(
                r,
                complete=True,
                issued=True,
                state="complete",
                finish="stop",
                demand_scorable=True,
                model_ready=True,
                verified_feasible=True,
                elapsed=2,
                request_s=1,
            )
            for r in d.schedule("pilot", d.PILOT, SEEDS)
        ]
        q = pilot(z, dict(free=2, with_backup=1))[0]["projected"]["0"]["elapsed"]
        self.assertEqual((q["point"], q["crosscheck"]), (4536, 4536))
        sets = {
            G: {
                a: [([[j, 1]], True, a + str(j)) for j in range(3)]
                for a in ["hidden", "A", "B", "C"]
            }
        }
        self.assertTrue(all(v["matched"] == v["full"] for v in dispersion(sets, 1)))


class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(journal, "RUNS", self.tmp / "runs"))
        self.enterContext(patch.object(journal, "REPORTS", self.tmp / "reports"))
        self.net = self.enterContext(
            patch("socket.socket.connect", side_effect=AssertionError)
        )
        self.a = case()
        self.s = next(r for r in d.schedule("mock", GROUPS, SEEDS) if r["g"] == G)
        self.a = case(self.s["g"])
        self.frame = {self.s["g"]: [self.a] * 5}

    def tearDown(self):
        self.net.assert_not_called()

    def db(self, root, create):
        log = self.enterContext(journal.Ledger(root, "unit", create))
        log.slots = [self.s]
        log.m = dict(mode="mock", name="unit", machine={}, code={}, preflight={})
        log.frame = self.frame
        log.history = frame.index([self.a])
        log.a = {"assignment": {self.s["g"]: 0}, "prompts": {}, "streams": SEEDS}
        log.a["prompts"][self.s["slot"]] = d.digest(
            journal.render(self.s, self.frame, log.a["assignment"])
        )
        return log

    def test_interruption(self):
        for point in [
            "intent",
            "response",
            "parsed",
            "beginsolve10",
            "solve1",
            "scored",
            "complete",
        ]:
            root = self.tmp / point
            root.mkdir()
            db = self.db(root, True)
            send = Mock(return_value=dict(text=d.instance(self.a), finish="stop"))
            real = db.add

            def stop(slot, k, v, real=real, point=point):
                real(slot, k, v)
                if k == point:
                    raise KeyboardInterrupt

            db.add = stop
            with self.assertRaises(KeyboardInterrupt):
                engine.step(db, self.s, send)
            db.db.close()
            saved = self.db(root, False)
            engine.run(
                saved,
                send,
                review=True,
                solver=Mock(side_effect=AssertionError)
                if point in ("solve1", "scored", "complete")
                else solver.solve,
            )
            self.assertEqual(send.call_count, int(point != "intent"))
            r = next(engine.rows(saved))
            self.assertTrue(r["complete"])
            self.assertFalse(r["qualified"])
            if point != "intent":
                self.assertTrue(
                    r["physical_copy"]
                    and r["demand_scorable"]
                    and r["verified_feasible"]
                )

    def test_before_and_during_dispatch(self):
        db = self.db(self.tmp, True)
        with patch.object(db, "add", side_effect=OSError):
            self.assertRaises(OSError, engine.run, db, Mock())
        self.assertEqual(len(db.order), 0)
        send = Mock(side_effect=KeyboardInterrupt)
        self.assertRaises(KeyboardInterrupt, engine.run, db, send)
        self.assertRaises(ValueError, engine.run, db, send)
        self.assertEqual(send.call_count, 1)
        engine.run(db, review=True)
        self.assertEqual(next(engine.rows(db))["failure"], "dispatch_ambiguous")

    def test_recovery_and_fresh_second_stage(self):
        db = self.db(self.tmp, True)
        send = Mock(return_value=dict(text=d.instance(self.a), finish="stop"))

        def staged(a, stage):
            if stage == 1:
                return dict(
                    input_sha=d.sha(d.instance(a)),
                    stage=1,
                    settings=d.FIRST,
                    code=9,
                    solutions=0,
                    status="unresolved",
                    runtime_s=6,
                    work=1,
                )
            return solver.solve(a, stage)

        self.assertRaises(
            RuntimeError,
            engine.run,
            db,
            send,
            solver=Mock(side_effect=RuntimeError("licence")),
        )
        self.assertRaises(ValueError, engine.run, db, send)
        engine.run(db, review=True, solver=staged)
        self.assertEqual(send.call_count, 1)
        self.assertTrue(next(engine.rows(db))["verified_feasible"])

    def test_report_and_redaction(self):
        db = self.db(self.tmp, True)
        engine.run(db, Mock(return_value=dict(text="sensitive", finish="stop")))
        with patch.object(report, "table", side_effect=OSError):
            self.assertRaises(OSError, report.report, db)
        report.report(db, export=True)
        with zipfile.ZipFile(next(self.tmp.rglob("review.zip"))) as z:
            for n in z.namelist():
                b = z.read(n)
                self.assertNotIn(b"sensitive", b)
                self.assertNotIn(d.SYSTEM.encode(), b)
        self.assertEqual(len(db.order), 1)

    def test_crashed_head_and_writers(self):
        with journal.lock(self.tmp):
            with self.assertRaises(BlockingIOError), journal.lock(self.tmp):
                pass
        db = self.db(self.tmp, True)
        self.assertRaises(ValueError, engine.run, db, Local(0))
        with db.db:
            db.db.execute("update head set n=1")
        self.assertRaises(ValueError, journal.Ledger, self.tmp, "unit")

    def test_manifest(self):
        with patch.object(
            journal, "synthetic", return_value={g: [case(g)] * 5 for g in GROUPS}
        ):
            seal = journal.create("mock", "example")
            self.assertRaises(FileExistsError, journal.create, "mock", "example")
            with (
                self.assertRaises(ValueError),
                journal.opened("mock", "example", "wrong"),
            ):
                pass
            with (
                patch.object(journal, "code", return_value={}),
                self.assertRaises(ValueError),
                journal.opened("mock", "example", seal),
            ):
                pass
            p = journal.path("mock", "example") / "allocation.json"
            d.atomic(p, {})
            with self.assertRaises(ValueError), journal.opened("mock", "example", seal):
                pass


class TechnicalChecks(unittest.TestCase):
    def test_wave_gate(self):
        from types import SimpleNamespace

        z = d.schedule("pilot", d.PILOT, SEEDS)
        e = {
            s["slot"]: dict(
                complete=True,
                parsed=dict(
                    result=dict(
                        flags=dict(
                            final_present=True,
                            delivery_ok=True,
                            json_object_ok=True,
                            cutoff=False,
                        )
                    )
                ),
            )
            for s in z[:27]
        }
        db = SimpleNamespace(slots=z, events=e)
        self.assertEqual(engine.wave1(db), [])
        for r in z[:27]:
            f = e[r["slot"]]["parsed"]["result"]["flags"]
            if r["n"] == 30:
                f["delivery_ok"] = False
            if r["n"] == 20 and r["arm"] == "A":
                f["cutoff"] = True
        self.assertEqual(len(engine.wave1(db)), 2)

    def test_complete_wave_projections(self):
        keys = "prompt completion total request_s elapsed stage1_s stage2_s validation_s score_s parse_s persistence_s bytes_before_commit peak_client peak_server swap_delta min_available"
        records = [
            dict(
                s,
                complete=True,
                issued=True,
                state="complete",
                finish="stop",
                demand_scorable=True,
                model_ready=True,
                verified_feasible=True,
                **dict.fromkeys(keys.split(), 2),
            )
            for s in d.schedule("pilot", d.PILOT, SEEDS)
        ]
        disk = dict(free=1000, with_backup=1)
        result, cells = pilot(records, disk)
        self.assertEqual(result["verdict"], "TECHNICALLY READY")
        self.assertEqual(result["projected"]["1"]["request_s"]["point"], 4536)
        self.assertTrue(any(c["observed"] == 6 and c["n"] == 30 for c in cells))
        records[0]["cutoff"] = True
        self.assertEqual(pilot(records, disk)[0]["verdict"], "REVIEW")
        records[1]["incident"] = "configuration_mismatch"
        self.assertEqual(pilot(records, disk)[0]["verdict"], "BLOCKED")

    def test_scorable_context_and_numeric_edges(self):
        raw = d.instance(case())
        f = assess(G, '{"extra":{"v":1,"v":1},' + raw[1:])[0]
        self.assertFalse(f["json_object_ok"])
        self.assertTrue(f["demand_scorable"])
        a = example()
        a["production_time"][1] = 0
        self.assertFalse(flags(a)["model_ready"])
        f = assess(
            G,
            raw.replace(
                '"production_time":[1,', '"production_time":[1.00000000000000000001,'
            ),
        )[0]
        self.assertFalse(f["model_ready"])
        self.assertFalse(f["spec_ok"])

    def test_full_tie(self):
        z = [
            dict(
                r,
                complete=True,
                demand_scorable=True,
                qualified=False,
                credits=[12] * 5,
                S=0.2,
                ties=5,
                E=0,
                status="infeasible",
            )
            for r in d.schedule("mock", GROUPS, SEEDS)
        ]
        stats = analyse(z, SEEDS, "mock")
        self.assertEqual([v["holm"] for v in stats["tests"].values()], [1] * 3)
        self.assertEqual(stats["arms"]["A"]["five_way"], 756)

    def test_verified_input_identity(self):
        a = case()
        s = solver.solve(a, 1)
        self.assertRaises(ValueError, solver.recheck, dict(a, capacity=[700] * 20), s)
        s["plan"]["inventory"][0][-1] = 1
        self.assertRaises(ValueError, solver.recheck, a, s)

    def test_none_delivered(self):
        self.assertFalse(assess(G, None, "stop")[0]["delivery_ok"])
        self.assertFalse(assess(G, None, "length")[0]["demand_scorable"])

    def test_documented_cli(self):
        import shlex

        body = (d.ROOT / "docs/experiment-02.md").read_text()
        commands = [
            s
            for s in body.splitlines()
            if s.startswith("experiment02 ") and "()" not in s and "--help" not in s
        ]
        self.assertGreater(len(commands), 20)
        for line in commands:
            parser().parse_args(shlex.split(line.replace("$ENDPOINT", d.ENDPOINT))[1:])

    def test_listener_inventory(self):
        from clsp.experiment02 import environment as env

        with patch.object(
            env.subprocess,
            "run",
            return_value=Mock(
                returncode=0, stderr="", stdout="p42\nf4\nn127.0.0.1:8080\n"
            ),
        ):
            self.assertEqual(env.listener(), ["p42", "n127.0.0.1:8080"])

    def test_empty_technical_report(self):
        # A report double, no allocated pilot, no live collection object.
        from types import SimpleNamespace

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(journal, "REPORTS", Path(tmp).resolve()),
        ):
            root = Path(tmp)
            (root / "events.sqlite").touch()
            fake = SimpleNamespace(
                m=dict(mode="pilot", name="double", machine={}, code={}, preflight={}),
                a=dict(fixtures={}),
                events={},
                order=[],
                root=root,
                seal="unit",
                last="mockhead",
                slots=d.schedule("pilot", d.PILOT, SEEDS),
            )
            report.report(fake, export=True)
            out = next(root.rglob("pilot.json"))
            self.assertEqual(d.read(out)["verdict"], "REVIEW")
            self.assertEqual(d.read(out.parent / "coverage.json")["unissued"], 54)
            self.assertFalse((out.parent / "inference.json").exists())
            self.assertRaises(ValueError, report.report, fake, True)
