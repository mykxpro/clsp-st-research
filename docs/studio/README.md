# Studio v2 · Researcher handover

[Home](../../README.md) · [Equations and examples](../pipelines.md) · [Original CLI](../experiment-02.md) · [Manual and Controlled v1](../baseline/README.md)

## Choose a mode

`python3 -B studio.py --demo` is a read-only tour at <http://127.0.0.1:8765>. Both experiments use generated teaching data and production prompt renderers. The small witnesses are checked in Python. The IIS excerpt is illustrative. The demo hides local studies and blocks writes, including the earlier workflows. The workspace keeps the Three.js assistant in view across the message panel, experiment picker and new run settings. Reading views release the scene. Drag, zoom, reset or switch it off. A static view is available if WebGL fails.

For research use the existing environment. On a new Apple Silicon Mac the following commands create a separate environment. The recorded setup used Python 3.14.10. A working Gurobi installation and licence are required for solving. The [audit dependencies](../../audits/trigeiro/requirements.txt) are separate.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-research.txt
.venv/bin/python -B studio.py
```

Only when ready to deploy a model, use a separate terminal in the project directory. Choose **one** of these for the default port. Check that the port is free. Stop only your own idle process with Control+C. Studio never replaces a running server.

```sh
.venv/bin/python -m clsp.studio.serve --model mlx-community/Qwen3.6-35B-A3B-4bit --port 8080
.venv/bin/python -m clsp.studio.serve --model mlx-community/gpt-oss-20b-MXFP4-Q4 --port 8080
```

Use a complete local snapshot in the standard Hugging Face hub cache with a valid `refs/main`. The launcher uses offline mode, pins the snapshot, disables prompt caching, restricts serving to one model and records a process receipt. Loading and hashing large weights can take time. With separate servers, set the matching environment variables before starting Studio, for example `CLSP_GPT_PORT=8080 CLSP_QWEN_PORT=8081 .venv/bin/python -B studio.py`. The retained Qwen3 8B profile uses `CLSP_QWEN8_PORT`. Earlier workflows use 8080.

Select the MLX indicator in the header to inspect the served model and local launch command. **Refresh** checks the loopback listener, its command and the local snapshot. A plain MLX command with a matching explicit model can support free text. For this external process Studio cannot prove the loaded bytes. New studies require the pinned launcher. A dropdown alone never reloads a model. Reserve the machine for one study and avoid independent command-line clients. The lease serialises Studio jobs in this checkout. Other programs can still use the machine.

## Check the MLX worker

The Studio launcher selects MLX-LM's single-request decoder for every registered model, including unseeded requests. MLX-LM 0.32.2 can otherwise batch even one request. Long batched Qwen completions can accumulate Metal resources in the padding cache ([MLX-LM issue 1845](https://github.com/ml-explore/mlx-lm/issues/1845)). The receipt and new run metadata record `single-request-v1`. No sampling seed is added. Document this runtime change when comparing with earlier runs.

**Refresh** and the request checks query the generation worker. You can also check it without generating any tokens.

```sh
curl -i http://127.0.0.1:8080/health
```

Look for HTTP 200 and `{"status":"ok"}`. HTTP 503 means the worker is down even if the port is open. Restart the failed launcher and refresh Studio. Experiment 01 pauses without consuming a slot when the check fails before reservation. If a failure occurs after reservation, inspect the saved error and review delivery before recovery. Studio never automatically retries. Unknown repair deliveries count once and prevent formal paired inference under the current rules. Incompatible frozen runs retain their records. **Repeat** creates a fresh draft under the current software.

For an **optional live hardware test** with the pinned Qwen 3.6 server idle, run this from the repository root.

```sh
PYTHONPATH=. .venv/bin/python -B tests/mlx_stress.py --live
```

This sends two local synthetic requests outside the studies. The first uses thinking, temperature 0.3 and a test-only token bias to reach exactly 24,576 tokens without an early stop. The second checks an ordinary short reply on the same worker. Allow several minutes. Use `--tokens 128` for a quick connectivity check. Only metadata and sampled process RSS are printed. RSS excludes some GPU allocations and cannot measure the Metal buffer count. This check exercises the decoding path. A full study may still encounter other failures.

## Use the application

The switch under the robot opens **Test Pipeline**, **Experiments** or **Manual**. The header opens **Results** and **Guide**.

- **Test Pipeline** opens with an empty message field. On small screens, expand **Message settings** for reasoning, token limits and temperature. Type in **Message** and select **Send** or press Command+Enter. The reply replaces the message box. Use **Back to message** to edit your draft, **View last reply** to read it again, or **Clear** to remove both. The body contains a single user message. Default reasoning omits the override. GPT-OSS accepts low, medium and high. Qwen accepts thinking on or off. The server checks rendered prompt length plus completion tokens against the model context. Research requests also have a 32,768-token ceiling. Missing or unknown limits block dispatch. The final reply and usage stay in the current job in memory until cleared or replaced. Tool calls, analysis fields and recognised reasoning blocks are excluded. There is no solver action, automatic save or retry.
- **Manual** preserves separate Generate, Solve and Repair steps. Earlier workflows include Controlled v1 and Pilot 03. The seven-case historical repairs are an archive without a generation design.
- **Results → Experiment 01 → formal-01 → Repeat** opens an independent draft. Choose Qwen 3.6 and choose thinking separately for generation and repair. Inspect the changes, seed, cost assumptions, blockers and rendered messages. **Start new run** executes the scheduled study. At the original 50 rounds that means 150 generations. Only proven infeasibility opens the three branches, each with at most three counted calls. The generation-only pilot has 18 requests. Its schedule is fixed.
- **Results → Experiment 02 → Repeat** on a technical pilot preserves its synthetic schedule and sampling seeds. A new pilot has 9 configurations × 3 conditions × 2 waves. It still requires the audited 540 records to check physical copying. Restore the verified local data tree and `reports/trigeiro-audit/` described in the [audit guide](../../audits/trigeiro/README.md). Historical review bundles are available for comparison. Their settings alone cannot approve a new formal study.
- **Experiment 02 formal** requires a completed Studio pilot with the same deployment, sampling, code and environment. Investigate incidents, document the decision and review the slow projection, disk budget and worst-case 189 solver hours. A blocked pilot cannot pass. Choose New run → formal or Repeat on a formal run, then select the reviewed pilot. Preview uses synthetic messages. **Freeze formal assignment** is an explicit private allocation with a new seed. It performs no generation. Open that frozen ID and explicitly choose **Start formal generation** for 108 × 7 × 3 = 2,268 requests. Never repeat to continue a frozen study. A repeat creates a separate study and draw.
- **Pause** takes effect at a safe boundary. Closing a tab leaves the Python worker running. Reopen Results to inspect progress. **Resume** uses the same ID. After an interruption inspect the last slot and local journal, then document the decision. Unknown delivery consumes its slot without replay. Solver recovery can retry a saved input. A configuration mismatch, broken seal or incomplete initial freeze requires investigation. Preserve the folder. Never edit a manifest or delete a reservation to force progress.
- **Compare** restricts selection to the same experiment and phase. Check versions, settings, planned denominators and actual repair cohorts before reading outcomes. Compare the three repair arms within the same original. Independently generated cohorts cannot be paired by row. Resource figures are model-process RSS samples, request seconds and reported completion tokens. Missing historical fields stay unavailable. The 150 seconds per generation preview is an illustrative planning assumption.
- **Offline references** are separate actions on complete formal runs. Experiment 01 minimises the largest relative change in integer capacities at 89–91% nominal utilisation. Experiment 02 improves cost for fixed, feasible but unproven schedules, with a warm start and up to 300 seconds per job. It leaves first-attempt qualification intact.

## Evidence and file map

| Location | Role |
|---|---|
| `clsp/studio/server.py`, `web/studio.*`, `web/scene.js` | Serve loopback HTTP, navigation, settings, progress and the 3D assistant. |
| `clsp/studio/api.py`, `models.py`, `serve.py` | Route named actions, render synthetic traces, validate local connections and send final-only requests. |
| `clsp/studio/runs.py`, `adapters.py` | Rebuild the catalogue from run directories, verify seals and route validated designs into the native engines. Register designs in `DESIGNS` with defaults, validation, description, storage and execution. Engine-specific recovery and metrics live in the adapters. |
| `research_runs/studio/01-<id>/` | Experiment 01 state, checked solves, IIS files, references and CSV exports. |
| `runs/experiment-02/studio/02-<id>/` | Experiment 02 restricted schedule, transactional ledger, dispatch markers, offline jobs and private `reports/<head>/` including coverage and statistical analysis. |
| Both new stores | `studio.json` binds configuration, parent, model identity, code digest and environment. `manifest.json` fixes native settings. `progress.json` tracks state. Final `metrics.json` and `export.json` contain summaries. Export in Results downloads the public projection with current status. |
| `research_runs/`, `runs/experiment-02/`, `reports/`, `archive/` | Existing native records, independent reviews and archived pilot runners. The development tree is a separate version. Use the exact archived source and Git state for historical checksum replay. |

The local paper links expose the corrected Formal-01 addendum, four crosscheck tables and the matched pilot assessment. Journals, raw messages, private assignments and solver plans have no generic file-serving route. Review names and investigator notes before sharing exports. The server is for a trusted local machine.

## Verification commands

Run from the root with the research environment. The tests use disposable folders and fake HTTP services. The browser test requires Chrome, Node and Playwright Core. The audit checks additionally require the private audit and SciPy.

```sh
.venv/bin/python -B -m unittest discover -s tests
.venv/bin/python -B -m unittest discover -s audits/trigeiro
npm install --prefix /tmp/clsp-ui playwright-core@1.66.1
NODE_PATH=/tmp/clsp-ui/node_modules PYTHON="$PWD/.venv/bin/python" node tests/studio_browser.cjs
```

For the full network-disabled rehearsal in a disposable Git checkout with the research dependencies installed, run `.venv/bin/python -B -m clsp.experiment02 dry-run studio-rehearsal`. It writes mock evidence. Use a fresh ID for each rehearsal. See [verification notes](verification.md).
