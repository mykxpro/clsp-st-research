"""Stop only the Studio and Qwen processes launched from this checkout."""

import os
import signal

import psutil

from clsp.paths import PROJECT_ROOT
from clsp.studio import models
from clsp.studio.runs import exclusive


def local_processes():
    launchers, workers = [], []
    port = str(models.port_for(models.QWEN))
    for proc in psutil.process_iter(["name"]):
        if not (proc.info["name"] or "").lower().startswith("python"):
            continue
        try:
            if proc.uids().real != os.getuid() or proc.cwd() != str(PROJECT_ROOT):
                continue
            args = proc.cmdline()[1:]
            while args and args[0] in ("-B", "-u"):
                args = args[1:]
            if args[:2] == ["-m", "scripts.start"] or args[:1] == ["studio.py"]:
                launchers.append(proc)
            elif args[:6] == ["-m", "clsp.studio.serve", "--model", models.QWEN, "--port", port]:
                workers.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return launchers, workers


def stop():
    launchers, workers = local_processes()
    if not launchers and not workers:
        print("Studio and the project Qwen server are already stopped.")
        return
    if any(c.status == psutil.CONN_ESTABLISHED for p in workers for c in p.net_connections()):
        raise SystemExit("MLX has a connected client. Finish the request and retry.")
    for p in launchers:
        if p.is_running():
            p.send_signal(signal.SIGINT)
    _, pending = psutil.wait_procs(launchers, timeout=15)
    if pending:
        raise SystemExit("Studio is still shutting down. Wait a moment and retry.")
    # Covers a standalone worker or one left behind by an older launcher.
    for p in workers:
        if p.is_running():
            p.terminate()
    _, pending = psutil.wait_procs(workers, timeout=5)
    if pending:
        raise SystemExit("The MLX worker is still running.")
    print("Stopped the project services.")


if __name__ == "__main__":
    try:
        with exclusive(PROJECT_ROOT):
            stop()
    except (ValueError, psutil.Error) as exc:
        raise SystemExit(f"Could not stop the project services. {exc}") from None
