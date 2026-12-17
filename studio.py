"""Loopback-only web interface for the notebook's CLSP-ST workflow."""

import argparse
import json
import mimetypes
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from uuid import uuid4

import experiment_history as history
from clsp import llm, paths
from clsp.controlled import BANDS, BLOCKS, DEFAULT_SEED, SIZES, VERSION, Controlled
from clsp.generation_report import next_request
from clsp.instances import input_digest
from clsp_model import solve_instance
from generate_instance import generate_instance, generation_prompt
from repair_instance import MAX_REPAIRS, repair_instance

WEB = paths.PROJECT_ROOT / "web"


def connection():
    """Probe the already running MLX server without loading or generating a model."""
    try:
        with urlopen(llm.LLM_BASE_URL + "/models", timeout=2) as response:
            models = [m["id"] for m in json.load(response)["data"]]
        return {"online": True, "models": models}
    except (OSError, ValueError, TypeError, KeyError):
        return {"online": False, "models": []}


def active_file(name):
    """Web requests may only select named JSON files in the active experiment folder."""
    if not isinstance(name, str) or Path(name).name != name:
        raise ValueError("Select an active instance.")
    paths.instance_identity(name)
    path = paths.INSTANCES_DIR / name
    if not path.is_file() or path.is_symlink():
        raise ValueError("Instance not found. Refresh the history.")
    return path


def state():
    used, failures = history.load_repair_history()
    rows = history.load_results()
    # Do not let a CSV row for an older revision operate on a different file.
    metadata = {}
    for event in history._events():
        if event.get("stage") in ("generation_finished", "repair_finished"):
            result = event.get("result") or {}
            if not result.get("filename") or not result.get("input_sha256"):
                continue
            key = (result["filename"], result["input_sha256"])
            metadata[key] = {
                field: event.get(field)
                for field in (
                    "prompt_tokens",
                    "completion_tokens",
                    "total_tokens",
                    "reasoning_detected",
                    "finish_reason",
                    "user_prompt",
                    "design",
                    "metrics",
                )
            }
    for row in rows:
        key = (row["filename"], row["input_sha256"])
        row.update(metadata.get(key, {}))
        row.update(active=False, latest=False, iis=False, used=used.get(key, int(row["attempt"])))
        try:
            path = active_file(row["filename"])
            instance = json.loads(path.read_bytes())
            if input_digest(instance) != key[1]:
                continue
            # Compare nominal demand time and available capacity for each period.
            row["capacity"] = instance["capacity"]
            row["workload"] = [
                sum(q * t for q, t in zip(period, instance["production_time"], strict=True))
                for period in zip(*instance["demand"], strict=True)
            ]
            row["active"] = True
            row["latest"] = paths.latest_version(path) == path
            row["iis"] = row["feasibility"] == "Infeasible" and paths.has_current_iis(path)
        except (ValueError, OSError, TypeError, KeyError):
            continue
    return {
        "rows": sorted(
            rows, key=lambda row: row.get("updated_utc") or row["file_modified_utc"], reverse=True
        ),
        "failures": failures[::-1],
        "protocol": {
            "version": VERSION,
            "sizes": SIZES,
            "bands": list(BANDS),
            "blocks": BLOCKS,
            "seed": DEFAULT_SEED,
        },
        "defaults": {
            "model": llm.LLM_MODEL,
            "thinkingModels": llm.THINKING_MODELS,
            "generation": llm.GENERATION_REASONING,
            "repair": llm.REPAIR_REASONING,
            "limit": MAX_REPAIRS,
            "generationTokens": llm.GENERATION_MAX_TOKENS,
            "repairTokens": llm.REPAIR_MAX_TOKENS,
            "endpoint": llm.LLM_BASE_URL,
        },
    }


def generation_options(data):
    options = {
        "products": data.get("products"),
        "periods": data.get("periods"),
        "user_prompt": data.get("prompt"),
    }
    mode = data.get("mode", "manual")
    if mode == "controlled":
        options["controlled"] = Controlled(
            series=data.get("series"),
            pressure=data.get("pressure"),
            phase=data.get("phase", "pilot"),
            seed=data.get("seed", DEFAULT_SEED),
            replicate=data.get("replicate", 1),
        )
    elif mode != "manual":
        raise ValueError("Unknown generation mode.")
    elif not isinstance(options["user_prompt"], str):
        raise TypeError("Enter a generation prompt.")
    generation_prompt(**options)
    return options


def next_options(data):
    model = data.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Choose a model.")
    row = next_request(
        data.get("series"), model, data.get("phase", "pilot"), data.get("seed", DEFAULT_SEED)
    )
    if not row:
        raise ValueError("Every request in this plan has already started.")
    return {
        "products": row["products"],
        "periods": row["periods"],
        "pressure": row["controlled"].pressure,
        "replicate": row["controlled"].replicate,
    }


def run_experiment(data, progress):
    """Run exactly the requested step. Only a separate solve may determine feasibility."""
    action = data.get("action")
    if action not in ("generate", "solve", "repair"):
        raise ValueError("Unknown action.")
    model = data.get("model", llm.LLM_MODEL)
    if action == "generate":
        generation = generation_options(data)
    if action != "solve":
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Choose a model.")
        stage = "generation" if action == "generate" else "repair"
        options = llm.reasoning_options(model)
        default = llm.GENERATION_REASONING if action == "generate" else llm.REPAIR_REASONING
        effort = data.get(stage, default if options == llm.GPT_EFFORTS else None)
        if effort is not None and effort not in options:
            raise ValueError(f"Invalid reasoning setting for {model}. Check the selected model.")
        if not connection()["online"]:
            raise ValueError("MLX is offline. Start your local server, then try again.")

    if action == "generate":
        progress(stage="generate")
        path = generate_instance(
            model=model,
            reasoning_effort=effort,
            **generation,
        )
        progress(stage="generate", filename=path.name)
        return

    path = active_file(data.get("filename"))
    if data.get("digest") != input_digest(json.loads(path.read_bytes())):
        raise ValueError("The selected file changed. Reload the page before continuing.")
    if action == "solve":
        progress(stage="solve", filename=path.name)
        solve_instance(path)
        return

    if paths.latest_version(path) != path:
        raise ValueError("Select the latest version before requesting a repair.")
    progress(stage="repair", filename=path.name)
    # The existing module reads the raw IIS from disk and enforces the attempt budget.
    repaired = repair_instance(path, model=model, reasoning_effort=effort)
    progress(stage="repair", filename=repaired.name)


class Runner:
    """One local worker keeps slow MLX calls off the HTTP threads, across page refreshes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = {"running": False}
        self.research_busy = False

    def snapshot(self):
        with self.lock:
            return self.job.copy()

    def update(self, **fields):
        with self.lock:
            self.job.update(fields)

    def start(self, data):
        with self.lock:
            if self.job["running"] or self.research_busy:
                raise RuntimeError("An experiment is already running.")
            self.job = {
                "id": uuid4().hex,
                "running": True,
                "stage": data.get("action"),
                "filename": data.get("filename"),
                "started": time.time(),
            }
            self.pool.submit(self._run, data)
            return self.job.copy()

    def research(self, data):
        from clsp.pilot03.api import web

        if data.get("action") == "view":
            return web(data)
        with self.lock:
            if self.job["running"] or self.research_busy:
                raise RuntimeError("An experiment is already running.")
            self.research_busy = True
        try:
            return web(data)
        finally:
            with self.lock:
                self.research_busy = False

    def _run(self, data):
        try:
            run_experiment(data, self.update)
        except Exception as error:  # noqa: BLE001 - report worker failures to the waiting UI.
            self.update(error=str(error) or type(error).__name__)
        finally:
            self.update(running=False, finished=time.time())


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, content_type="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        hosts = {f"{host}:{self.server.server_port}" for host in ("127.0.0.1", "localhost")}
        host = self.headers.get("Host")
        return host in hosts and self.headers.get("Origin", "http://" + host) == "http://" + host

    def do_GET(self):
        if not self.local():
            return self.reply({"error": "Local requests only."}, status=403)
        route = urlsplit(self.path).path
        try:
            if route == "/api/state":
                return self.reply(state())
            if route == "/api/connection":
                return self.reply(connection())
            if route == "/api/job":
                return self.reply(self.server.runner.snapshot())
            if route == "/api/results.csv" and history.RESULTS_FILE.is_file():
                return self.reply(history.RESULTS_FILE.read_bytes(), "text/csv")
            if route.startswith("/api/detail/"):
                path = active_file(route.removeprefix("/api/detail/"))
                iis = paths.iis_path_for(path)
                instance = json.loads(path.read_bytes())
                return self.reply(
                    {
                        "instance": instance,
                        "digest": input_digest(instance),
                        "iis": iis.read_text()
                        if paths.has_current_iis(path) and not iis.is_symlink()
                        else None,
                    }
                )
            file = (WEB / (route.lstrip("/") or "index.html")).resolve()
            if file.is_relative_to(WEB) and file.is_file():
                return self.reply(
                    file.read_bytes(), mimetypes.guess_type(file)[0] or "application/octet-stream"
                )
            self.reply({"error": "Not found."}, status=404)
        except (ValueError, OSError, KeyError) as error:
            self.reply({"error": str(error)}, status=400)

    def do_POST(self):
        if not self.local() or self.headers.get_content_type() != "application/json":
            return self.reply({"error": "Local JSON requests only."}, status=403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536:
                raise ValueError("Request must be between 1 byte and 64 KB.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise TypeError("Expected a JSON object.")
            if self.path == "/api/pilot03":
                try:
                    result = self.server.runner.research(data)
                except Exception as error:
                    return self.reply({"error": str(error)}, status=409)
                return self.reply(result)
            if self.path == "/api/prompt":
                return self.reply({"prompt": generation_prompt(**generation_options(data))})
            if self.path == "/api/next":
                return self.reply(next_options(data))
            if self.path == "/api/run":
                return self.reply(self.server.runner.start(data), status=202)
            self.reply({"error": "Not found."}, status=404)
        except (ValueError, RuntimeError, TypeError) as error:
            self.reply(
                {"error": str(error)}, status=409 if isinstance(error, RuntimeError) else 400
            )

    def log_message(self, fmt, *args):
        if args[1] not in ("200", "202", "304"):
            super().log_message(fmt, *args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.runner = Runner()
        print(f"Agentic OR at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Closing after any active experiment finishes.")
        finally:
            server.runner.pool.shutdown()


if __name__ == "__main__":
    main()
