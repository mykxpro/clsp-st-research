"""Loopback-only synthetic Studio integration tests. All writes live in a temporary tree."""

import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from clsp.experiment02 import design as d
from clsp.experiment02.fixtures import fixtures
from clsp.studio import models
from clsp.studio import server as studio
from clsp.studio.adapters import Originality
from clsp.studio.runs import Manager, Run, exclusive

INSTANCE = dict(
    num_products=3,
    num_periods=5,
    demand=[[15] * 5 for _ in range(3)],
    capacity=[1] * 5,
    production_time=[1] * 3,
    setup_time=[2] * 3,
    setup_cost=[50] * 3,
    holding_cost=[1] * 3,
    initial_inventory=[0] * 3,
)


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        assert self.path == "/health"
        self.send_response(self.server.health)
        self.end_headers()
        self.wfile.write(self.server.health_body)

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.calls.append(body)
        if self.server.break_after == len(self.server.calls):
            self.server.health = 503
            self.close_connection = True
            return
        if self.server.http != 200:
            self.send_error(self.server.http)
            return
        msg = body["messages"]
        if len(msg) == 1:
            output = "<think>PRIVATE</think>" + msg[0]["content"]
        elif "seed" in body:
            output = self.server.fixtures.get(msg[-1]["content"], "{}")
        elif "repair assistant" in msg[0]["content"]:
            output = json.dumps(dict(capacity=[51] * 5))
        else:
            output = json.dumps(INSTANCE)
        model = "mismatch" if self.server.mismatch else body["model"]
        v = dict(
            model=model,
            choices=[
                dict(
                    message=dict(role="assistant", content=output, reasoning="PRIVATE"),
                    finish_reason="stop",
                )
            ],
            usage=dict(prompt_tokens=3, completion_tokens=5, total_tokens=8),
        )
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(v).encode())


class FakeTransport(models.Transport):
    def __init__(self, p, research=True):
        self.p = p
        self.context = 32768
        self.pid = os.getpid()
        self.tok = self

    def verify(self):
        models.check_health(self.p["port"])
        return self.pid

    def fingerprint(self):
        return "fake-digest"

    def apply_chat_template(self, *a, **kw):
        return [1, 2, 3]

    def encode(self, text, **kw):
        return [1, 2]


class Lab(Manager):
    def __init__(self, root, port):
        super().__init__(root)
        self.port = port

    def profile(self, model):
        return dict(
            models.profile(model, False),
            online=True,
            context=32768,
            serial=True,
            decode_mode=models.DECODE_MODE,
            port=self.port,
            revision="synthetic",
            served=model,
        )

    def client(self, p, research=True):
        return FakeTransport(p)


def fake_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    server.calls = []
    server.health = server.http = 200
    server.health_body = b'{"status":"ok"}'
    server.break_after = None
    server.mismatch = False
    frame, _ = fixtures({})
    g = next(iter(frame))
    a = frame[g][0]
    server.fixtures = {d.messages(g, "A")[-1]["content"]: d.instance(dict(a, capacity=[1] * 20))}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class StudioV2(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(TemporaryDirectory())
        self.root = Path(self.temp).resolve()
        self.server = fake_server()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.m = Lab(self.root, self.server.server_port)
        self.enterContext(patch.object(Originality, "history", return_value=({}, {})))

    def payload(self, exp, parent=None):
        c = self.m.default(exp, parent)
        if exp == "01":
            c["replications"] = 1
        else:
            d.atomic(self.root / "reports/trigeiro-audit/settings.json", {})
        if parent:
            c["model"] = models.QWEN if c["model"] == models.GPT else models.GPT
            for k in ("generation", "repair"):
                if k in c:
                    c[k]["reasoning"] = "off" if c["model"] == models.QWEN else "high"
        data = dict(config=c, id=exp + "-" + uuid4().hex, parent=parent, action="start")
        data["confirmation"] = self.m.preview(data)["confirmation"]
        return data

    def test_text(self):
        for i, prompt in enumerate(
            ["  hello!  ", "[1, 2, 3]", "Plan production for 5 products.\nAny format."]
        ):
            model = [models.GPT, models.QWEN, models.GPT][i]
            opts = dict(tokens=40, temperature=0.2, reasoning=["high", "on", "default"][i])
            reply = models.text_request(
                dict(model=model, prompt=prompt, generation=opts),
                self.m.client(self.m.profile(model)),
            )
            self.assertNotIn("PRIVATE", str(reply))
            self.assertEqual(reply["text"], prompt if i else prompt.lstrip())
            self.assertEqual(self.server.calls[-1]["messages"], [dict(role="user", content=prompt)])
        self.assertNotIn("chat_template_kwargs", self.server.calls[-1])
        self.assertEqual(len(self.server.calls), 3)
        self.assertEqual(list(self.root.iterdir()), [])
        self.server.mismatch = True
        with self.assertRaises(ValueError):
            models.text_request(
                dict(model=model, prompt="hello", generation=opts),
                self.m.client(self.m.profile(model)),
            )

    def repeat(self, exp):
        hashes = {}
        parent = None
        for i in range(2):
            data = self.payload(exp, parent)
            k = data["id"]
            before = len(self.server.calls)
            self.m.action(data, lambda **kw: None)
            self.m = Lab(self.root, self.server.server_port)
            r = self.m.get(k)
            self.assertEqual(r["state"], "complete")
            self.assertEqual(r["parent"], parent)
            self.assertEqual(len(self.m.index()), i + 1)
            sent = self.server.calls[before:]
            self.assertEqual(len(sent), 12 if exp == "01" else 54)
            for body in sent:
                self.assertEqual(body["model"], data["config"]["model"])
                stage = (
                    "repair"
                    if "repair assistant" in body["messages"][0]["content"]
                    else "generation"
                )
                for name, val in models.sampling(body["model"], data["config"][stage]).items():
                    self.assertEqual(body[name], val)
            if exp == "01":
                self.assertEqual(r["metrics"]["repair_cohort"], 3)
                self.m.action(dict(id=k, action="reference", seal=r["seal"]), lambda **kw: None)
                self.assertIn("reference", self.m.get(k)["metrics"]["cases"][0])
            else:
                self.assertEqual(r["metrics"]["requests"], 54)
            self.assertNotIn("PRIVATE", str(r))
            with self.assertRaises(ValueError):
                self.m.action(data, lambda **kw: None)
            self.assertEqual(len(self.server.calls), before + len(sent))
            if parent:
                self.assertNotEqual(k, parent)
                self.assertEqual(hashes, {p: d.filehash(p) for p in hashes})
            parent = k
            folder = self.m.folder(k)
            hashes = {p: d.filehash(p) for p in folder.rglob("*") if p.is_file()}
            self.assertIn(folder / "export.json", hashes)

    def test_repair_repeat(self):
        self.repeat("01")

    def test_originality_repeat(self):
        self.repeat("02")

    def test_pause_unknown_and_resume(self):
        a = self.payload("01")
        k = a["id"]
        f = self.m.folder(k)
        self.server.mismatch = True
        with self.assertRaisesRegex(ValueError, "uncertain"):
            self.m.action(a, lambda **kw: None)
        self.assertTrue(d.read(f / "state.json")["generations"]["g001"]["model_mismatch"])
        self.server.mismatch = False
        resume = dict(
            id=k, seal=self.m.get(k)["seal"], action="recover", reason="Checked the failed response"
        )
        self.m.action(resume, lambda **kw: d.atomic(f / "pause", True))
        self.assertEqual(self.m.get(k)["state"], "paused")
        with self.assertRaises(ValueError):
            self.m.action(dict(resume, config={}), print)
        self.m.action(dict(id=k, seal=resume["seal"], action="resume"), lambda **kw: None)
        self.assertEqual(len(self.server.calls), 9)
        self.assertEqual(self.m.get(k)["state"], "complete")
        m = d.read(f / "studio.json")
        m["config"]["seed"] = 42
        d.atomic(f / "studio.json", m)
        with self.assertRaises(ValueError):
            Run(f)

    def test_generation_only_pilot_and_repeat(self):
        data = self.payload("01")
        data["config"].update(mode="pilot", size=None, replications=3)
        preview = self.m.preview(data)
        self.assertEqual(
            (preview["planned"], preview["repair_limit"], len(preview["prompts"])), (18, 0, 6)
        )
        data.update(confirmation=preview["confirmation"])
        with self.assertRaises(ValueError):
            self.m.action(dict(data, id="01-" + uuid4().hex), print)
        self.m.action(data, lambda **kw: None)
        self.assertEqual(len(self.server.calls), 18)
        self.assertEqual(self.m.get(data["id"])["metrics"]["repair_branches"], {})
        self.assertEqual(self.m.default("01", data["id"]), data["config"])

    def test_guards(self):
        for model in models.MODELS:
            for n in (False, -1, 0, 131073, 2.1):
                with self.assertRaises(ValueError):
                    models.sampling(model, dict(tokens=n, temperature=0.6, reasoning="default"))
        with self.assertRaises(ValueError):
            models.Transport(dict(online=False))
        with self.assertRaises(ValueError):
            self.m.get("../formal-01")
        with self.assertRaises(ValueError):
            self.m.paper("../../license")
        with self.assertRaises(ValueError):
            FakeTransport(self.m.profile(models.GPT)).tokens(
                dict(model=models.GPT, messages=[], max_tokens=32766)
            )
        with exclusive(self.root), self.assertRaises(ValueError), exclusive(self.root):
            pass
        x = self.payload("02")
        x["config"].update(mode="formal", seed=None, replications=7)
        with patch.object(d, "labels", side_effect=AssertionError):
            for op in ("freeze", "start"):
                with self.assertRaises(ValueError):
                    self.m.action(dict(x, action=op), print)
        self.assertFalse(self.server.calls)

    def test_macos_listener_formats(self):
        with patch.object(models.subprocess, "run") as command, patch("psutil.Process") as proc:
            proc.return_value.cmdline.return_value = [
                "python",
                "-m",
                "mlx_lm.server",
                "--model",
                models.QWEN,
            ]
            for descriptor in ("", "f4\n"):
                command.return_value.stdout = f"p123\n{descriptor}n127.0.0.1:8080\n"
                self.assertEqual(models.listener(8080)["model"], models.QWEN)
            for output in (
                "p123\nf4\nn*:8080",
                "p123\nf4\nn127.0.0.1:8080\nf5\nn*:8080",
                "p123\np456\nn127.0.0.1:8080",
                "p123\nf4\nn127.0.0.1:8081",
            ):
                command.return_value.stdout = output
                with self.assertRaises(ValueError):
                    models.listener(8080)

    def test_occupied_port_and_served_identity(self):
        from clsp.studio.serve import check_port

        with self.assertRaisesRegex(ValueError, "unavailable"):
            check_port(self.server.server_port)
        with patch.object(
            models,
            "listener",
            return_value=dict(model=models.QWEN, pid=os.getpid(), born=1, serial=False),
        ):
            profile = models.profile(models.GPT)
            self.assertFalse(profile["online"])
            self.assertEqual(profile["served"], models.QWEN)
            with self.assertRaises(ValueError):
                models.Transport(profile)
        self.assertEqual(self.server.calls, [])

    def test_scoped_launcher_rejects_other_weights(self):
        from types import SimpleNamespace

        from clsp.studio import serve

        class Provider:
            def __init__(self, options):
                self.options = options
                self._model_map = {}

            def load(self, name, *rest):
                self.is_batchable = True
                return self._model_map[name]

        obj = serve.provider(
            SimpleNamespace(ModelProvider=Provider), self.m.profile(models.QWEN), None
        )
        self.assertIn("synthetic", obj.load(models.QWEN))
        self.assertFalse(obj.is_batchable)
        obj.load(models.QWEN)
        self.assertFalse(obj.is_batchable)
        self.assertEqual(obj.options.prompt_cache_size, 0)
        with self.assertRaises(ValueError):
            obj.load(models.GPT)
        with self.assertRaises(ValueError):
            obj.load(models.QWEN, "other")

    def test_worker_health_and_receipt(self):
        model = models.QWEN
        info = dict(
            model=model,
            pid=1,
            born=1,
            serial=True,
            receipt=dict(revision="a" * 40, weights="test", decode_mode=models.DECODE_MODE),
        )
        cache = self.root / ".cache/huggingface/hub" / ("models--" + model.replace("/", "--"))
        (cache / "refs").mkdir(parents=True)
        (cache / "refs/main").write_text("a" * 40)
        d.atomic(
            cache / "snapshots" / ("a" * 40) / "config.json", dict(max_position_embeddings=32768)
        )
        with (
            patch.object(Path, "home", return_value=self.root),
            patch.object(models, "port_for", return_value=self.server.server_port),
            patch.object(models, "listener", return_value=info),
        ):
            p = models.profile(model)
            self.assertTrue(p["online"])
            self.assertEqual(models.identity(p)["decode_mode"], models.DECODE_MODE)
            self.server.health = 503
            failed = models.profile(model)
            self.assertFalse(failed["online"])
            self.assertIn("503", failed["error"])
            self.server.health = 200
            for body in (b'{"status":"unavailable"}', b'bad', b'{}'):
                self.server.health_body = body
                self.assertFalse(models.profile(model)["online"])
            self.server.health_body = b'{"status":"ok"}'
            del info["receipt"]["decode_mode"]
            self.assertFalse(models.profile(model)["online"])
        self.assertFalse(self.server.calls)

    def test_outage_before_generation_and_repair_keeps_slots(self):
        a = self.payload("01")
        key = a["id"]
        folder = self.m.folder(key)
        for stage in ("generate", "repair"):
            self.server.health = 200

            def outage(**kw):
                if kw.get("stage") == stage:
                    self.server.health = 503

            with self.assertRaisesRegex(models.BeforeDispatch, "503"):
                self.m.action(a, outage)
            run = self.m.get(key)
            self.assertEqual(run["state"], "paused")
            state = d.read(folder / "state.json") if (folder / "state.json").exists() else {}
            self.assertEqual(len(state.get("generations", {})), int(stage == "repair"))
            self.assertEqual(len(self.server.calls), int(stage == "repair"))
            for case in state.get("cases", {}).values():
                self.assertTrue(all(not b["calls"] for b in case["branches"].values()))
            a = dict(id=key, action="resume", seal=run["seal"])
        self.server.health = 200
        self.m.action(a, lambda **kw: None)
        self.assertEqual(self.m.get(key)["state"], "complete")
        self.assertEqual(len(self.server.calls), 12)

    def test_worker_dies_during_repair(self):
        a = self.payload("01")
        self.server.break_after = 2
        with self.assertRaisesRegex(ValueError, "worker_unavailable"):
            self.m.action(a, lambda **kw: None)
        run = self.m.get(a["id"])
        self.assertEqual(run["state"], "interrupted")
        s = d.read(self.m.folder(a["id"]) / "state.json")
        branches = s["cases"]["g001"]["branches"]
        (call,) = [c for branch in branches.values() for c in branch["calls"]]
        self.assertEqual(call["failure"], "worker_unavailable")
        self.assertEqual(call["outcome"], "transport_error")
        self.assertFalse(call["model_mismatch"])
        self.assertEqual(len(self.server.calls), 2)
        worker = studio.Runner(self.m)
        self.addCleanup(worker.pool.shutdown)
        request = dict(action="open", id=a["id"])
        self.assertNotIn("recovery_blocker", studio.api.route(worker, request))
        with patch("clsp.studio.runs.code", return_value={"source": "changed"}):
            self.assertIn("Repeat", studio.api.route(worker, request)["recovery_blocker"])
        self.assertEqual(run, self.m.get(a["id"]))

    def test_http_failure_is_recorded_once(self):
        a = self.payload("01")
        self.server.http = 503
        with self.assertRaisesRegex(ValueError, "HTTP 503"):
            self.m.action(a, lambda **kw: None)
        record = d.read(self.m.folder(a["id"]) / "state.json")["generations"]["g001"]
        self.assertFalse(record["model_mismatch"])
        self.assertEqual(record["http"], 503)
        self.assertEqual(len(self.server.calls), 1)

    def test_synthetic_freeze_launch_offline(self):
        # Use a fixed test layout. No private population, labels, formal RNG or real calls.
        from clsp.experiment02 import journal, report
        from clsp.studio import runs

        c = self.m.default("02")
        key = "02-" + uuid4().hex
        folder = self.m.folder(key)
        d.atomic(self.root / "reports/trigeiro-audit/settings.json", {})
        meta = dict(
            id=key,
            planned=54,
            config=c,
            deployment=models.identity(self.m.profile(c["model"])),
            weights="fake-digest",
            code=runs.code(),
            environment=runs.environment(),
        )
        d.atomic(folder / "studio.json", meta)
        d.atomic(folder / "progress.json", dict(seal=d.digest(meta), state="running"))
        Run(folder).finish(
            dict(verdict="REVIEW", projected={"slow": 400}, budget=dict(disk_bytes=1))
        )
        self.m.action(
            dict(
                id=key,
                action="review",
                seal=d.digest(meta),
                reason="Confirmed mock pilot review and budget",
                budget=dict(disk_bytes=1),
            ),
            print,
        )
        c = dict(c, seed=None, mode="formal", replications=7)
        data = dict(id="02-" + uuid4().hex, config=c, pilot=key, action="freeze")
        history, _ = fixtures({})
        g = next(iter(history))
        test_frame = {g: history[g] * 5}
        slots = [
            dict(
                slot="synthetic-" + a,
                g=g,
                arm=a,
                wave=0,
                order=i + 1,
                seed=i,
                block="unit",
                **d.factors(g),
            )
            for i, a in enumerate("ABC")
        ]
        allocation = dict(
            slots=slots,
            assignment={g: 0},
            streams={},
            prompts={s["slot"]: d.digest(d.messages(g, s["arm"], history[g][0])) for s in slots},
        )
        with (
            patch.object(Originality, "history", return_value=(test_frame, {})),
            patch.object(journal, "layout", return_value=allocation),
            patch.object(journal, "labels", side_effect=AssertionError),
            patch.object(report, "report") as output,
        ):
            with patch.object(
                Originality, "describe", return_value=dict(version="test", planned=3, prompts={})
            ):
                data["confirmation"] = self.m.preview(data)["confirmation"]
                self.m.action(data, lambda **kw: None)
            r = self.m.get(data["id"])
            self.assertEqual(r["state"], "frozen")
            self.assertNotIn("assignment", r)
            self.assertFalse(self.server.calls)
            with self.assertRaises(ValueError):
                self.m.action(data, print)
            next_action = dict(id=r["id"], seal=r["seal"], action="launch")
            self.m.action(next_action, lambda **kw: None)
            self.assertEqual(len(self.server.calls), 3)
            self.assertTrue(output.call_args.kwargs["confirm"])
            budget = self.m.get(r["id"])["budget"]
            with self.assertRaises(ValueError):
                self.m.action(dict(next_action, action="reference"), print)
            self.m.action(dict(next_action, action="reference", budget=budget), lambda **kw: None)
            self.assertEqual(len(self.server.calls), 3)

    def test_request_boundaries_and_busy(self):
        from threading import Event

        worker = studio.Runner(self.m)
        ready = Event()
        release = Event()

        def wait(data, progress):
            ready.set()
            release.wait(3)

        with patch.object(self.m, "action", wait):
            worker.start({"action": "start"}, True)
            self.assertTrue(ready.wait(2))
            with self.assertRaises(RuntimeError):
                worker.start({"action": "text"}, True)
            release.set()
            worker.pool.shutdown()
        self.assertFalse(worker.snapshot()["running"])

    def test_02_interruption_no_replay(self):
        a = self.payload("02")
        k = a["id"]
        with patch.object(FakeTransport, "__call__", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.m.action(a, lambda **kw: None)
        f = self.m.folder(k)
        self.assertEqual(len(list((f / "issued").iterdir())), 1)
        self.m.action(
            dict(
                id=k,
                action="recover",
                reason="Ambiguous receipt consumed",
                seal=self.m.get(k)["seal"],
            ),
            lambda **kw: d.atomic(f / "pause", True),
        )
        self.assertEqual(self.m.get(k)["state"], "paused")
        self.assertFalse(self.server.calls)
