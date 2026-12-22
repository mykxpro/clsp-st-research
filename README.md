# CLSP-ST Studio

## Start MLX and the frontend

Paste this into **one Terminal window** from any folder on your Mac.

```sh
~/clsp-st-research/start
```

1. The command starts Qwen 3.6 35B with Apple MLX on port 8080, or reuses a running MLX server.
2. When you see **MLX ready**, the frontend starts. Open **[Studio](http://127.0.0.1:8765)** and send a message in **Test Pipeline**.

The warning `mlx_lm.server is not recommended for production` is expected. Leave Terminal open while the model loads. You don’t need to run the command again.

**Stop** with **Ctrl+C**. If MLX was already running in another terminal, press **Ctrl+C** there too to stop it.

## One-time setup on a new Mac

On an Apple silicon Mac with Python 3.14, run these commands once after cloning the repo into your home folder. Then use the command above.

```sh
cd ~/clsp-st-research
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-research.txt
.venv/bin/hf download mlx-community/Qwen3.6-35B-A3B-4bit
```

<details>
<summary>Run MLX and Studio in separate terminals</summary>

**Terminal 1** starts MLX. Skip this step if your server is already running.

```sh
cd ~/clsp-st-research && .venv/bin/python -m clsp.studio.serve --model mlx-community/Qwen3.6-35B-A3B-4bit --port 8080
```

**Terminal 2** starts Studio once [MLX health](http://127.0.0.1:8080/health) shows `{"status":"ok"}`.

```sh
cd ~/clsp-st-research && .venv/bin/python studio.py
```

Open [Studio](http://127.0.0.1:8765). Keep both terminals open.

</details>
