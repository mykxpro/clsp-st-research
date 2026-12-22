"""Start the local MLX worker before Studio and stop only the worker we launched."""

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
        if time.monotonic() >= deadline:
            raise SystemExit(f"MLX did not become ready. {profile.get('error', 'Check the port.')}")
        time.sleep(1)


def main():
    try:
        check_port(8765)
    except ValueError:
        raise SystemExit("Port 8765 is busy. Check http://127.0.0.1:8765 for Studio.") from None

    port = models.port_for(models.QWEN)
    try:
        existing = models.listener(port)
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Cannot verify MLX on port {port}. {exc}") from None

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
            worker = subprocess.Popen(
                [sys.executable, "-B", "-m", "clsp.studio.serve", "--model", model, "--port", str(port)],
                start_new_session=True,
            )
        wait_for_mlx(model, worker)
        print("MLX ready. Starting Studio. Press Ctrl+C here to stop.")
        server.main()
    finally:
        if worker is not None and worker.poll() is None:
            worker.send_signal(signal.SIGINT)
            try:
                worker.wait(timeout=15)
            except subprocess.TimeoutExpired:
                worker.terminate()
                worker.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
