"""Start the local MLX worker and optionally Studio in the foreground."""

import argparse
import signal
import subprocess
import sys
import time

from clsp.studio import models, server
from clsp.studio.serve import check_port


def wait_for_mlx(model, worker):
    deadline = time.monotonic() + 300
    while True:
        if worker is not None and worker.poll() is not None:
            raise SystemExit("MLX stopped during startup. Check the message above.")
        profile = models.profile(model)
        if profile["online"] and (worker is None or profile["pid"] == worker.pid):
            return
        if worker is None or time.monotonic() >= deadline:
            reason = profile.get("error", "Check the port.")
            raise SystemExit(
                f"MLX is not ready. {reason} To stop this project's server, run ~/clsp-st-research/stop"
            )
        time.sleep(1)


def shutdown(signum, frame):
    # A closed Terminal window sends SIGHUP. Unwind even if stderr is gone.
    raise SystemExit(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("studio", "mlx"), default="studio", nargs="?")
    mode = parser.parse_args().mode
    # Studio parses its own arguments.
    sys.argv = sys.argv[:1]
    if mode == "studio":
        try:
            check_port(8765)
        except ValueError:
            raise SystemExit("Port 8765 is busy. Check http://127.0.0.1:8765 for Studio.") from None

    port = models.port_for(models.QWEN)
    try:
        existing = models.listener(port)
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Cannot verify MLX on port {port}. {exc}") from None

    signal.signal(signal.SIGHUP, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    worker = None
    try:
        if existing:
            model = existing["model"]
            if models.port_for(model) != port:
                raise SystemExit(f"Studio expects {model} on a different port.")
            print(f"Using the existing MLX server for {model}.")
        else:
            model = models.QWEN
            print(f"Loading {model}. Wait for “MLX ready” after the production warning.")
            # Keep Ctrl+C in the launcher so Studio can finish any active job first.
            # The worker watches this pipe for EOF if the launcher disappears.
            worker = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "clsp.studio.serve",
                    "--model",
                    model,
                    "--port",
                    str(port),
                    "--managed",
                ],
                stdin=subprocess.PIPE,
                process_group=0,
            )
        wait_for_mlx(model, worker)
        print(f"MLX ready at http://127.0.0.1:{port}/v1")
        if mode == "mlx":
            if worker is not None:
                print("Leave this terminal open. Press Ctrl+C to stop MLX.")
                raise SystemExit(worker.wait())
            return
        print("Starting Studio. Press Ctrl+C here to stop.")
        server.main()
    finally:
        if worker is not None:
            worker.stdin.close()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
