# CLSP-ST Studio

Run all commands from the repository root. Studio serves the frontend directly, so there’s no Node.js build step.

## Preview the frontend

With Python 3.11 or newer, start the read-only demo and open [Studio](http://127.0.0.1:8765).

```sh
python3 studio.py --demo
```

Stop the demo with **Ctrl+C** before starting Studio with a model.

## Serve a local LLM with Apple MLX

On an Apple silicon Mac with Python 3.14, set up the environment and download the model once. Leave the download in the default Hugging Face cache.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-research.txt
.venv/bin/hf download mlx-community/Qwen3.6-35B-A3B-4bit
```

In **terminal 1**, start the MLX server and leave it running.

```sh
.venv/bin/python -m clsp.studio.serve --model mlx-community/Qwen3.6-35B-A3B-4bit --port 8080
```

For a smaller model, use `mlx-community/Qwen3-8B-4bit` in both commands.

In **terminal 2**, check that MLX returns `{"status":"ok"}`, then start the frontend.

```sh
curl -fsS http://127.0.0.1:8080/health
.venv/bin/python studio.py
```

Open [Studio](http://127.0.0.1:8765), select the served model in **Test Pipeline**, and send a message. If the model is still loading, open the MLX indicator and select **Refresh**.
