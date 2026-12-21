> Earlier workflows. For new studies use [Studio v2](../studio/README.md). Existing archived runs are read-only in Studio.

# CLSP-ST benchmark experiments

Use [the notebook](../../notebooks/clsp_st_experiments.ipynb) to generate capacitated lot-sizing instances with a local language model, solve them with Gurobi and test capacity-only repairs. The notebook and the command-line scripts use the same Python functions.

## Pilot 03 · Paired repair

Open the [study guide](../pilot-03/README.md) for the opt-in workflow. The [historical repair plan](../pilot-03/historical.json) has seven cases and 21 branches. The separate [generation pilot](../pilot-03/generation.json) has 18 requests. After the pilot, freeze one size for the formal study. Its default is **50 independent replications per user prompt, 150 generation requests in 50 randomised blocks**. Only formal schedules accept `--replications`.

Run `.venv/bin/python -B -m clsp.pilot03 plan --kind pilot` for a read-only preview. In Studio, open [pilot results](http://127.0.0.1:8765/pilot03.html?kind=pilot) or the [formal design preview](http://127.0.0.1:8765/pilot03.html?kind=formal) after restarting the local server. **Load plan** previews a design. The first formal generation requires explicit confirmation and sends one request. In the notebook run only the final Pilot 03 section. These tools share the same study files under `research_runs/`. No study starts on page load or preview.

See the [Pilot 03 evaluation](../pilot-03/review.md) for the recorded pilot outcomes. The public repository includes schedules and summary results. Studio reads only local data. On a fresh clone, start with the generation or formal preview. Replaying historical cases requires the original private `outputs/` files and matching history.

## Controlled v1 generation

**Manual** remains the free-form baseline. Leave the mode unchanged to use the usual 3 × 5 defaults or to edit dimensions and the brief. The manual draft stays in the browser when you change modes. Historical requests never receive an inferred pressure label.

**Controlled v1** is LLM generation with explicit numerical targets. Python supplies only scalar targets and the nine-field contract. The model supplies every array entry. Python measures the result without synthesising values, rescaling data, rebalancing capacity or selecting instances through a solver.

| Size | Pilot purpose | Target workload W₀ | Target capacity C₀ |
| --- | --- | ---: | ---: |
| 3 × 5 | Baseline and regression checks | 1,350 | 1,500 |
| 6 × 15 | Main scale, comparable to G30 in dimensions | 8,100 | 9,000 |
| 6 × 30 | Longer horizon, comparable to G62 in dimensions | 16,200 | 18,000 |

| Requested pressure | Inclusive lot-for-lot range | Aim | Target sum of item setup times S₀ |
| --- | --- | ---: | ---: |
| Low | 95–100% | 98% | 8N |
| Medium | 105–110% | 108% | 18N |
| High | 115–125% | 120% | 30N |

For N products and T periods the targets are W₀ = 90NT, C₀ = 100NT and a production-time sum of 2N. The requested demand mean is 45. The 70N to 130N period-capacity preference applies only during generation. Matching an anchor exactly is optional. [Trigeiro, Thomas & McClain (1989)](https://doi.org/10.1287/mnsc.35.3.353) motivate studying capacity tightness with setups. [Fragkos, Degraeve & De Reyck (2016)](https://doi.org/10.1287/ijoc.2016.0691) motivate studying the planning horizon. The numerical anchors and bands are our pilot design choices. Matching dimensions alone does not reproduce a published benchmark or establish a hardness class.

### Run just one request

- **Studio** · Restart the local Studio after installing the code. In Generation select Controlled v1, a model and a fresh series ID such as `pilot-dec-a`. Select Pilot and keep the seed fixed. Use **Next plan row** to populate the next unstarted cell without calling the model. Alternatively select the size, pressure and replicate directly. **Preview prompt** renders the exact user message. **Generate instance** makes one request. A saved original is pending until you click **Solve instance**. Neither generation nor measurement launches a repair.
- **Notebook** · Run Setup. In Step 1 keep `GENERATE_NEW = True`, set `MODE = "controlled"`, `SERIES = "pilot-dec-a"` and `USE_NEXT = True`. With `PREVIEW_ONLY = True` the cell only prints the prompt. Change that flag to `False` and run Step 1 once to generate. Run Step 2 separately. Steps 3 and 4 continue to use the existing raw IIS workflow. Step 5 reads the controlled report even when no original has been saved. Use `SUMMARY_SERIES` and `MODEL_FILTER` to narrow it.
- **Exact example** · For the [rendered 6 × 15 High prompt](controlled-v1-6x15-high.txt), use `USE_NEXT = False`, `SIZE = (6, 15)`, `PRESSURE = "high"` and `REPLICATE = 1` in a fresh series. The target setup sum is 180, the production-time sum is 12 and per-period capacity preferences are 420–780. The nominal aim is 8,100 / 9,000 = 90%. The lot-for-lot aim is (8,100 + 15 × 180) / 9,000 = 120%. The prompt excludes seed, series, replicate, measured outcomes and repair information.

### Plan and review without model calls

Run these commands from the project root. They neither execute the notebook nor trigger recovery.

```sh
.venv/bin/python -B - <<'PY'
from clsp.workflows.controlled import plan
from clsp.workflows.generation_report import next_request, summary_markdown
from clsp.llm import LLM_MODEL
from clsp.workflows.generate import generation_prompt

series = "pilot-dec-a"
for order, request in enumerate(plan(series), 1):
    cell = request["controlled"]
    print(order, request["products"], request["periods"], cell.pressure, cell.replicate)
next_row = next_request(series, LLM_MODEL)
if next_row:
    print(generation_prompt(**next_row))
print(summary_markdown(series, LLM_MODEL))
PY
```

Pilot schedules three shuffled blocks of all nine cells, 27 requests per selected model. The default seed is 20261217. It determines the order only. Use Next plan row consistently to follow that order. Each model gets its own schedule. The series ID, phase, seed, size, requested pressure and replicate identify a slot for that model. A start consumes the slot, including transport errors, invalid replies, truncations and interruptions. A repeat of the same slot is blocked. Saving a duplicate output from a different slot is allowed. Run one producer at a time across Studio and the notebook. Use a new series ID when changing seed, phase or study. For planning only, `plan("main-a", phase="main")` schedules 20 blocks or 180 requests per model. Twenty is a planning value without a statistical power claim. No automatic batch execution or rejection sampling occurs.

Keep the model, reasoning choice, temperature (0.6) and token budget constant. The report flags differences within a model and series. Generation disables automatic SDK retries. Manual and controlled generation share the model configuration, system message and JSON contract. A new series ID separates controlled studies without moving historical data.

### What gets measured

The original validator still requires exactly nine fields, matching dimensions, product-major positive integer demands, positive integer capacities, positive finite processing times, setup times and costs, and zero initial inventory. Positive fractional times or costs can pass the schema. Every schema-valid response is saved unchanged through the standard JSON writer, even if trivial, duplicate, off-profile or impossible to repair within target. Invalid or truncated replies have no candidate. Solver status is separate from target compliance.

- **Nominal** utilisation is W/C. W is the production workload and C the sum of capacities. Setup time is excluded. **Lot-for-lot pressure** adds each item's setup time once per period with positive demand, then divides by C. Here this is (W + T × S)/C, where S sums item setup times. It describes a policy that replenishes each period. Earlier production may reduce setups. Pressure above 100% alone does not prove infeasibility.
- **Bands** use unrounded comparisons. The report preserves both requested and realised pressure. Gaps and out-of-band values are outside. Stored utilisation and share fields are ratios. Band limits and aims labelled `_pct` are percentages. Anchor deviations are measured minus requested in the original units.
- **Margins** subtract cumulative production workload and one mandatory setup per product with positive cumulative demand from cumulative capacity. Period 1 uses C[0] − w[0] − S. Negative margins prove a shortage in this zero-stock model. Nonnegative margins only pass a necessary check. Arrays use zero-based indices. Earliest negative periods and peak labels start at 1. Peak ties use the earliest occurrence.
- **Diversity** includes the population standard deviation divided by the mean for flattened demand and for capacity, repeated demand rows beyond the first, distinct peak dates, distinct processing and setup times, overloaded lot-for-lot periods, maximum capacity share, scaled row patterns and capacity variation. The stronger preferences are reported individually. Costs affect the objective.
- **In profile** requires schema validity, the requested dimensions, integer demands 10–100, integer processing times 1–3, positive integer setups and capacities, integer setup costs 50–500 and holding costs 1–10, zero stock, nominal 89–91%, a requested pressure hit and a nonnegative first margin. The capacity preference, heterogeneity, exact anchors and later margins are diagnostic. Joint hit means both utilisation bands alone.
- **Evidence** lives on generation events. `generation_rows()` in `clsp.workflows.generation_report` returns one read-only row per controlled operation with prompt, SHA-256 fingerprints, settings, available usage and metrics. The latest original status joins by filename **and** input hash. An unmatched saved candidate is Missing. Failed requests cannot inherit results from a reused filename. Exact repeats use the canonical digest. Physical repeats hash the same data without the two cost arrays. All requests remain in the denominator. The CSV schema is unchanged.
- **Solver difficulty** concerns the work required to find a witness or prove infeasibility for the original capacities. A time-limited incumbent proves feasibility. A timeout without a witness or proof is Undetermined. Pending means unsolved. **Repair difficulty** concerns how often and at what cost a repair procedure finds a suitable replacement. The number of distinct physical, in-profile, originally infeasible cases with possible targets measures the available study pool. It is not a repair success rate. There is no preset minimum sample size for that study.

### Exact target-existence test

The analysis asks whether **some** unrestricted positive integer capacity vector permits a feasible plan at 89–91% nominal utilisation. Its total may change. The inclusive admissible interval is `L = max(T, ceil(100W/91))` through `H = floor(100W/89)`, evaluated with integer arithmetic. An empty interval is impossible.

For positive integer demand in every cell, zero opening inventory, positive integer production and setup times, continuous production, binary per-period setups, no backlogging or setup carry-over, unlimited inventory and independently adjustable capacities without ceilings, the exact minimum is `C_min = W + S + (T − 1)`. Every item needs a first-period setup. Each later period either uses at least one setup time unit or is idle and still receives at least one capacity unit. Producing all demand in period 1 and allocating one unit to every later period attains the bound. Adding unused capacity attains every higher total. Thus `U_max = W/C_min` and the target exists exactly when `max(L, C_min) <= H`.

This proof makes no claim about realistic profiles. The witness is never generated or supplied as a repair. Unsupported assumptions return unknown with a reason unless an empty interval already proves impossibility. The shortcut is scoped to Controlled v1. Changing the repair restrictions requires rechecking the proof and versioning the design. These measurements never enter repair messages, authorise a repair or suppress one.

## Local 3D workspace

Keep MLX running at `127.0.0.1:8080`. From the project root, launch the studio in a separate terminal.

```sh
.venv/bin/python studio.py
```

Open [Agentic OR](http://127.0.0.1:8765/index.html). The server binds to loopback. Use `--port 8766` if 8765 is occupied. No Node installation or build step is needed.

- **Generate** lets you select a local model, edit the prompt and choose positive product and period counts. Expand the prompt to preview the full JSON requirements. The benchmark keeps the 90% target. Larger sizes can exceed model output or solver license limits.
- **Solve instance** checks the saved instance with Gurobi. The robot thinks during generation and smiles only after a feasible solve. Choose **New instance** to return to the form.
- **Repair instance** becomes available after an infeasible solve. The model uses the raw IIS to propose changes to capacity only. Choose **Test repaired instance** to run Gurobi on the saved proposal. Each original has three repair attempts, including token-limit failures. The count survives a refresh.
- **History** searches the same saved candidates used by the notebook. Select one to inspect its JSON, generation prompt when available, and current IIS. Export CSV downloads the full results table. Generation prompts are stored locally in the event log. The browser remembers the current draft and settings.

The server accepts one workflow at a time. Refreshing a tab does not cancel the active request. Avoid running simultaneous notebook and browser repairs for the same experiment. Stop the studio with Ctrl+C after the active job finishes.

[The Studio server](../../clsp/studio/server.py) serves the local API and [web/](../../web) interface. Three.js, Lucide icons, Inter and Manrope are bundled locally with their licenses under `web/vendor/`. Editing [web/scene.js](../../web/scene.js) changes the robot and its animations independently of the solver. Drag the robot to rotate the view and scroll to zoom.

## Run an experiment in the notebook

1. Open the notebook in `notebooks/` and select the project's `.venv` kernel. Run **Setup** again after editing Python modules. Setup clears the current selection.
2. In **Step 1**, generate an original or set `GENERATE_NEW = False` to resume. A bare filename such as `instance_004.json` selects that experiment. Leave `EXISTING_INSTANCE = None` to resume the highest numbered experiment.
3. In **Step 2**, solve the selected candidate. An infeasible solve produces an irreducible inconsistent subsystem (IIS). An undetermined solve needs another solver check before repair.
4. In **Step 3**, request one capacity repair. If the response hits the token limit, rerun Step 3 while attempts remain. For a saved proposal, run **Step 4** to test it. Repeat Steps 3 and 4 if necessary.
5. In **Step 5**, compare versions and filter by model. For a read-only review, run Setup and Step 5 alone.

The notebook enables generation and repair by default. Recovery is optional. **Run All** can make model requests and write experiment data. A local OpenAI-compatible server is needed for generation and repair. Solving requires a Gurobi license. The tested environment uses Python 3.14 on macOS, `ipykernel`, `IPython`, `openai`, `gurobipy` and an MLX LM server. File locking uses POSIX `fcntl`.

## Where files live

| Path | Purpose |
| --- | --- |
| `outputs/instances/` | Originals and repaired candidates, including unsolved proposals |
| `outputs/iis/` | Gurobi conflict reports named after the infeasible candidate |
| `outputs/history/experiment_results.csv` | Latest summary for each filename and input hash |
| `outputs/history/experiment_events.jsonl` | Chronological record of requests, counts, failures and solves |
| `archive/` | Historical files excluded from automatic selection, recovery and numbering |

Paths are anchored to the project. The scripts create missing directories when writing. Keep the whole `outputs/` tree together. To start a fresh series, stop active runs, move the entire tree to a unique folder such as `archive/baseline-01/`, then rerun Setup and generate a new original. To resume an archived series, first set aside the active tree, then restore the saved tree as `outputs/`.

For older flat layouts, place active JSON files in `outputs/instances/`, their `_iis.ilp` files in `outputs/iis/` and both history files in `outputs/history/`. Keep names intact and avoid merging runs that reuse numbers. The optional recovery cell re-solves incomplete candidates and rebuilds missing or stale diagnostics. It can recover model IDs and original timings from matching event records. Missing measurements stay blank. JSON files alone cannot recover token failures.

## Reasoning settings

Choose a model on Generate or Repair and use the controls directly below it. The browser remembers choices separately for each model family and step. Changes apply to the next request.

- **GPT-OSS** supports Low, Medium and High. Low still allows reasoning. The project defaults are Low for generation and High for repair. Use Reset to follow the project again, or choose Template default in Settings to omit the effort parameter.
- **Qwen3-8B-4bit** supports Default, On and Off. Default leaves the decision to the template, which normally enables thinking. On and Off send a boolean `enable_thinking` in MLX's `chat_template_kwargs`. Other Qwen variants may have fixed modes.
- **Other models** use their own defaults.

[clsp/llm.py](../../clsp/llm.py) holds project defaults and completion limits of 8,192 tokens for generation and 24,576 for repair. Restart `studio.py` and refresh the page after editing the Python configuration. Web controls take effect without restarting.

In the notebook, rerun Setup to load the configuration. Set the step's effort to `"low"`, `"medium"` or `"high"` for GPT-OSS, or `"on"` or `"off"` for the supported Qwen model. Use `None` for the template default. Notebook choices and browser overrides are independent.

History and Step 5 show the requested mode. The CSV and event log retain the column name `reasoning_effort` for compatibility. A blank or dash means no explicit mode was recorded. Detected reasoning is a separate observation in the event log.

## How to interpret results

- Attempt zero is the original. Each saved proposal and each repair ending with `finish_reason="length"` uses one of the attempts allowed by `MAX_REPAIRS` (currently three). A truncated response leaves no candidate, so a first saved repair may end in `_repaired_003.json`. An interrupted request, a blocked repair or another validation error leaves the count unchanged.
- The CSV stores the generator or repair model per version. Use `operation_id` in the event log to link starts and outcomes. Count outcomes once. Completion tokens may include reasoning. A missing reasoning count means the server did not supply a breakdown.
- Nominal utilisation is total production workload divided by total capacity. Setups consume capacity in the solver. Report feasibility separately from the 89–91% target and preservation of all fixed parameters.
- Use `load_results()` for candidate data and `load_repair_history()` for attempt counts and token failures. Run one repair at a time for a given original.

## Developer map

| Module | Responsibility |
| --- | --- |
| [clsp/workflows/generate.py](../../clsp/workflows/generate.py) | Generation prompt and candidate creation |
| [clsp/solver.py](../../clsp/solver.py) | Formulation, optimisation, IIS export and recovery |
| [clsp/workflows/repair.py](../../clsp/workflows/repair.py) | Eligibility, attempt budget and capacity validation |
| [clsp/history.py](../../clsp/history.py) | CSV updates, event logging and replay |
| [clsp/paths.py](../../clsp/paths.py) | Output layout, filenames, version selection and exclusive writes |
| [clsp/instances.py](../../clsp/instances.py) | Schema, utilisation and content fingerprints |
| [clsp/llm.py](../../clsp/llm.py) | Endpoint, model, token limits, usage and final-answer parsing |
| [clsp/workflows/controlled.py](../../clsp/workflows/controlled.py) | Design, plan, measurements and target test |
| [clsp/workflows/generation_report.py](../../clsp/workflows/generation_report.py) | Read-only schedule selection and generation report |
| [clsp/workflows/reporting.py](../../clsp/workflows/reporting.py) | Filtered Markdown tables for Step 5 |

The command-line equivalents below assume a fresh series. Replace the example filenames with the paths printed by each successful step. Run repair only after an infeasible solve.

```sh
.venv/bin/python -m clsp.workflows.generate
.venv/bin/python -m clsp.solver instance_001.json
.venv/bin/python -m clsp.workflows.repair instance_001.json
.venv/bin/python -m clsp.solver instance_001_repaired_001.json
```

Run the regression tests from the project root. They use temporary folders, simulated model responses and real small Gurobi solves.

```sh
.venv/bin/python -B -m unittest discover -s tests -v
```
