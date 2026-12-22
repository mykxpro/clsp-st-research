"""Regression checks for launcher ownership and stopping from another terminal."""

import os
import signal
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import psutil

from clsp.paths import PROJECT_ROOT
from clsp.studio import models
from scripts import start, stop


class LauncherTests(unittest.TestCase):
    def test_worker_exits_on_lost_pipe(self):
        # Exercise the actual watcher without importing MLX or opening a model.
        script = (
            "from clsp.studio.serve import watch_launcher; "
            "print('ready', flush=True); watch_launcher()"
        )
        with subprocess.Popen(
            [sys.executable, "-B", "-c", script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=PROJECT_ROOT,
        ) as child:
            try:
                self.assertEqual(child.stdout.readline(), b"ready\n")
                child.stdin.close()
                self.assertEqual(child.wait(timeout=5), -signal.SIGTERM)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_stop_matches_project_commands_only(self):
        def process(*args):
            p = Mock(info={"name": "Python"})
            p.uids.return_value.real = os.getuid()
            p.cwd.return_value = str(PROJECT_ROOT)
            p.cmdline.return_value = ["python", *args]
            return p

        launcher = process("-B", "-u", "-m", "scripts.start", "mlx")
        cmd = ["-m", "clsp.studio.serve", "--model", models.QWEN, "--port"]
        managed = process("-B", *cmd, "8080", "--managed")
        orphan = process("-B", *cmd, "8080")
        other = process(*cmd, "8080")
        other.cwd.return_value = "/another/checkout"
        processes = [launcher, managed, orphan, other, process(*cmd, "8089"), process("other.py")]
        with (
            patch.object(psutil, "process_iter", return_value=processes),
            patch.object(models, "port_for", return_value=8080),
        ):
            self.assertEqual(stop.local_processes(), ([launcher], [managed, orphan]))

    def test_does_not_stop_with_active_connection(self):
        launcher, worker = Mock(), Mock()
        worker.net_connections.return_value = [Mock(status=psutil.CONN_ESTABLISHED)]
        with patch.object(stop, "local_processes", return_value=([launcher], [worker])):
            with self.assertRaisesRegex(SystemExit, "connected client"):
                stop.stop()
        launcher.send_signal.assert_not_called()
        worker.terminate.assert_not_called()

    def test_unhealthy_existing_worker_fails_immediately(self):
        with patch.object(models, "profile", return_value=dict(online=False, error="Offline")):
            with self.assertRaisesRegex(SystemExit, "Offline"):
                start.wait_for_mlx(models.QWEN, None)
