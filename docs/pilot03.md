# Pilot 03 · Paired repair with Gurobi feedback

> To what extent can Gurobi-based feedback help an LLM repair infeasible capacitated lot-sizing instances with setup times while preserving predefined instance characteristics?

| Submitted subquestion | Where to look |
| --- | --- |
| How reliably does the model restore feasibility within three calls? | `rq1` and outcomes.csv |
| How well does it preserve capacity tightness and setup-time requirements? | `rq2_quality`, `rq2_sensitivity` and references.csv |
| Does detailed feedback improve repair compared with basic feedback? | `rq3_representatives`, C−A first, and `all_request_pairs` |

## Choose the study

| Study | Design | Scheduled generation | Repairs |
| --- | --- | ---: | --- |
| [Historical repair pilot](pilot03-historical.json) | Pilot 02 originals 001–006 and 008 | 0 | 21 branches, up to 63 calls |
| [Generation pilot](pilot03-generation.json) | G-A, G-B and G-C × 3×5 and 6×15 × 3 replicates | 18 | None |
| Formal | One frozen size × three prompts × **50 independent replicates per prompt** | **150** | Three branches per proven infeasible original |

Manual and Controlled v1 remain available with their own prompts, budgets, schedules and files. The local Pilot 02 diagnosis reports 11 truncations among 14 completed responses, including 10/10 High. All three Low responses were on case 005. These observations motivate the new pilot. They cannot establish an effect of reasoning effort. Never pool either pilot or earlier data with the formal sample.

### Preview without MLX or study writes

Run commands from the repository root. Read-only actions are `plan`, `view` and `report`. The historical preview shows provenance and order until the original has a fresh solve. [Case 008 examples](pilot03-feedback.md) show all three full feedback blocks without requiring a study.

~~~sh
.venv/bin/python -B -m clsp.pilot03 plan
.venv/bin/python -B -m clsp.pilot03 view --case 005
.venv/bin/python -B -m clsp.pilot03 plan --kind pilot
.venv/bin/python -B -m clsp.pilot03 view --kind pilot --case g001
.venv/bin/python -B -m clsp.pilot03 plan --kind formal --size 6x15
.venv/bin/python -B -m clsp.pilot03 plan --kind formal --size 3x5 --replications 12
~~~

Both formal sizes above are examples. Choose **one** after inspecting pilot structural yield, diversity and time. Record that decision and the ranges before the first formal request, independently of repair outcomes. The default comes from `FORMAL_REPS` in [design.py](../clsp/pilot03/design.py). A positive integer `--replications R` gives R independently shuffled blocks of three, 3R slots. Each block contains G-A, G-B and G-C once. Each label has one byte-identical rendered user prompt at that size across all blocks. The schedule seed (default 20261217) determines order only. Replicate and seed never enter the prompt or seed MLX. Each request starts with just two messages, with no shared conversation. Missing or failed slots receive no replacements. Inspect hashes in the plan.

### Execute later, only when ready

Start Studio with `.venv/bin/python studio.py`. Use the [generation dashboard](http://127.0.0.1:8765/pilot03.html?kind=pilot), [historical repairs](http://127.0.0.1:8765/pilot03.html?kind=historical) or [formal preview](http://127.0.0.1:8765/pilot03.html?kind=formal). **Load plan**, **Open**, **Resume** and **Next unstarted** only display data. Opening a case from the log shows its original, feedback, attempt history and prompt. The case retains its original solve status even after a successful repair.

1. For a new formal design, set a fresh study ID, one size, a seed and the number of calls per prompt. Studio starts with a suggested 3×5 and 50 calls per prompt. **Load plan** displays the total without saving anything. The first generation needs a separate confirmation tied to that exact plan. **Keep previewing** cancels. **Start and generate once** freezes the design and sends one live request. Subsequent **Generate once** clicks each use one new slot.
2. Use **Solve original** on saved instances. A formal infeasible original opens the three arms. Select any to inspect its prompt. The scheduled arm alone gets a repair button. Each click requests one proposal and solves a new valid vector. **Compute offline reference** runs the independent Gurobi check. Generation-only pilot rows end after solving.
3. **Results** shows valid and distinct counts, feasibility, band compliance, joint success and the case log. Use **Needs attention** for pending solves, unresolved calls, unfinished arms or missing references. Use **Export CSVs** to refresh the four CSVs and summary on the server under the loaded study. Export is available only after a study starts.
4. Closing the tab does not cancel a request. Reload the plan to see recorded progress. Studio remembers the last started settings per kind in this browser. The on-disk journal remains authoritative. To switch studies or browsers, enter the original ID, size, seed and count. Frozen settings cannot be changed in place.

The final section in [the notebook](../clsp_st_experiments.ipynb) is self-contained and defaults to viewing. Skip **Run All** because earlier cells are live baseline controls. Studio, the notebook and the CLI share the same study files. Pass the same kind, study ID, seed, size and replication count on every invocation. Defaults are `p03-history`, `p03-generation` and `formal-01`. Use a fresh `--study` for any new design.

**The following commands write study files.** For case 005, solve once, preview, then run all three arms in scheduled order. Only `paired` in this block uses MLX. It can submit up to nine requests, skips completed branches and can also solve an unstarted historical original. The reference runs separately and can be computed after the repairs.

~~~sh
.venv/bin/python -B -m clsp.pilot03 solve --case 005 --execute
.venv/bin/python -B -m clsp.pilot03 view --case 005 --arm B
.venv/bin/python -B -m clsp.pilot03 paired --case 005 --execute
.venv/bin/python -B -m clsp.pilot03 reference --case 005 --execute
.venv/bin/python -B -m clsp.pilot03 report
.venv/bin/python -B -m clsp.pilot03 export --execute
~~~

For one repair at a time, replace the paired command above with `.venv/bin/python -B -m clsp.pilot03 repair --case 005 --arm B --attempt 1 --execute`. Inspect the result before advancing. Order for 005 with the default seed is B → A → C. A stale attempt number is rejected. For the generation pilot, use the next unstarted row, then solve only if saved.

~~~sh
.venv/bin/python -B -m clsp.pilot03 generate --kind pilot --case g001 --execute
.venv/bin/python -B -m clsp.pilot03 solve --kind pilot --case g001 --execute
.venv/bin/python -B -m clsp.pilot03 report --kind pilot
~~~

Only generation and repair (including paired execution) need the local MLX endpoint at 127.0.0.1:8080. A generation failure stays in the denominator. The next request is a separate action. Use the same verbs with `--kind formal --size ...` for the eventual formal study.

## Settings and treatment integrity

Use `mlx-community/gpt-oss-20b-MXFP4-Q4` with the same server configuration throughout. The manifest declares the local snapshot and 131,072-token context. Confirm the served revision, context and template before starting. The API can expose the model name and usage but cannot independently attest the revision or internal reasoning. Both stages send `chat_template_kwargs.reasoning_effort=low`. Generation uses temperature 0.6 and 8,192 completion tokens. Every repair uses 0.3 and 24,576. SDK retries are disabled. Keep request duration, solver runtime and IIS extraction time separate. Inspect requested settings, sent settings, response ID/model and usage in the request rows. A reported model mismatch blocks formal inference.

G-A is conversational, G-B structured and G-C mathematical. All use the same domain suffix, system message and nine-field contract. Pilot choices are demand 10–100, production times 1–3, setup times 2–15, setup costs 50–500, holding costs 1–10, positive integer capacity and zero opening stock. Record domain deviations separately from schema validity. Keep schema-valid values unchanged, including off-target and infeasible outputs. No workload, total capacity or lot-for-lot pressure constraint is added to generation.

For every eligible original, branches use (study, case, original digest, arm). Each starts at the same immutable input with its own empty history and zero calls. A receives the infeasibility finding. B adds the complete verified IIS. C adds cumulative diagnostic margins, mandatory first-period demand and setups, and the total-capacity interval to B. C evaluates the combined package. All arms get the original once, the overriding current capacity and their own earlier proposals and outcomes. Reference results, plans and other branches are excluded.

The prefix margin subtracts production due so far and one setup per product demanded to date from cumulative capacity. Negative proves shortage. A nonnegative margin gives no feasibility guarantee. Lot-for-lot includes all setups in each period with demand and may be reduced later by producing early. For zero initial inventory, nominal utilisation excludes setups and equals W / sum(C). The exact inclusive integer total bounds are max(T, ceil(100W/91)) and floor(100W/89). An empty interval is reported.

A returned invalid, unchanged, repeated or truncated response consumes one of three slots. Only a new vector of exactly T positive integers proceeds to Gurobi. A fresh fixed model rebuilds setup links. Verified feasibility ends the branch even outside the band. Proven infeasibility updates that arm's capacity and IIS. Exported IIS files are per solve, bound to the candidate digest, fixed-model source hash, solve ID and byte hash. Missing, altered or nonminimal files block required feedback. No report is shortened or substituted.

### Resume safely

The first write freezes the design in `research_runs/<study>/state.json`. This atomic journal includes requests, solves, plans and recovery events. IIS files and reference results have separate directories. Do not edit the journal, replace the historical manifest or move the source files before import. Imports check saved hashes, generation events, solve evidence and CSV identity. Existing legacy files are never repaired in place. A per-study file lock serialises writers. A request reserves its slot on disk before sending. If the process stops, reload the same ID and inspect `view` first.

- For unknown repair delivery, explicitly consume the reserved slot with `recover --case 005 --arm B --reason "Connection lost after submission" --execute`. This keeps uncertainty visible and never resends. For unknown generation delivery use `recover --kind pilot --case g001 --reason "Interrupted delivery" --execute` to acknowledge the missing response.
- The same repair recovery command reruns only Gurobi for a stored pending or unresolved proposal, or refreshes an invalid IIS for the current candidate. For an unresolved original use `solve --case 005 --reason "Retry unresolved solve" --execute`. Prefix these commands with `.venv/bin/python -B -m clsp.pilot03`. Recovery never grants an extra model call.
- Use `report` for a read-only summary. `export --execute` refreshes `exports/summary.json`, `generation.csv`, `calls.csv`, `outcomes.csv` and `references.csv`. The journal retains the full audit history. Missing values remain blank or null.

## Reading the results

**Generation.** Each cell reports planned and started requests, parseable JSON and structurally valid saved instances per started request, target compliance per saved instance, feasibility per conclusive solve, and joint hits per started request. Joint requires a saved, feasible, on-target instance. The overall denominator is 150 only after 150 starts under the default formal design. Each prompt then has 50 starts. Pending, missing, invalid and truncated outcomes remain visible. Use the cell's token exhaustion, first-period shortages, distinct physical instances and mean request time with its measured count. Utilisation statistics use saved instances, sample SD and variance, median and inclusive quartiles. The generation export includes W, C, sum of setup times, lot-for-lot utilisation, first margin, demand dispersion, range checks and duplicate rows.

**RQ1.** A verified feasible candidate within three counted calls is recovery. Joint success additionally requires 89–91% and unchanged fixed data. Read confirmed counts over all eligible originals alongside unresolved counts, first-call hits, calls, valid proposals and truncations. Wilson 95% intervals use resolved branches. The target-attainable subgroup requires a verified reference incumbent. Separate initially inside and outside groups distinguish preservation from attainment.

**RQ2.** All changes are relative to the original. Report utilisation, absolute distance from 90% in percentage points, signed change in total capacity, maximum absolute relative period change and sum of absolute changes divided by original total. Setup preservation is an audited reconstruction invariant. Excess is 100 × (maximum change − proven reference minimum) only for joint successes. A negative excess below −0.00001 percentage points raises an audit error. Paired mean differences use only pairs with two joint successes and report that denominator. Show joint outcomes across all cases too. The ±5%, ±10%, ±20%, ±30%, ±50% and unrestricted comparisons are descriptive. A reference incumbent above a threshold without proof leaves that threshold unknown.

**RQ3.** A case is the unit of analysis. Use the first eligible scheduled occurrence of each physical input, excluding setup and holding costs from physical identity. All-request results remain separate. Read both, left only, right only and neither for each pair, with missing cases and 100 × (left only − right only) / complete pairs. C−A is primary. Formal inference uses two-sided exact McNemar tests on discordances, Holm-adjusting B−A and C−B together. The exploratory generation comparison separately enumerates fixed-margin 3×2 Fisher tables by probability, comparing joint hits with all other outcomes for the three prompts. Use only if independent requests and stable settings are defensible. Formal tests wait for complete generation and conclusive solves, and repair tests also require complete representatives without delivery uncertainty. Both pilots remain descriptive. Few discordances give limited precision. A large p-value does not establish equivalence.

## Offline validation

The fixed model minimises setup and holding costs under demand balances, continuous nonnegative production and inventory, binary setups and shared capacity. The independent MILP minimises the largest relative change from original period capacities using two linear inequalities per period, integer positive capacities and the exact total bounds. Its production link uses remaining demand times the setup binary because surplus final production can be removed. Each incumbent is rechecked in a fresh fixed model. A verified incumbent establishes attainability. Only an optimal status with an absolute distortion-to-bound difference at most 1e−7 establishes the minimum. Proven impossibility and unresolved solves remain distinct.

Each solve uses one thread, a 60-second limit, disabled dual reductions, zero relative MIP gap and 1e−9 absolute gap. Each feasible plan records objective, status, gap and optimality. Independent audits check balances, activation, nonnegativity, integrality, capacity and cost to 1e−5 absolute tolerance with 1e−9 relative tolerance for cost. The plan is separate from the minimum-change vector.

**Reproducibility check.** The local Sürie conversion index maps original TTM G30 to test0330. Two local copies matched. The [archive](https://www.suerie.de/testsets.html) also covers linked lots. Those solution values are unsuitable for direct comparison here. The optional [reader](../clsp/pilot03/g30.py) uses 6 products × 15 periods, capacities 728, original unit times 0.5, 0.7, 0.9, 1.1, 1.3, 1.5, setup times 40, 20, 20, 20, 40, 50, setup costs 800, 800, 600, 400, 400, 800 and holding costs 5, 5, 1, 3, 2, 1. It preserves zero demands. Opening stock and terminal requirements are zero. Positive holding costs discourage surplus final stock without imposing a new terminal equality. There is no backlogging, setup carry-over, lot linking or overtime. The overtime price file is excluded.

On this input Gurobi 14.0.0 returned an audited objective of **37,809**, bound 37,808.999999997555 and relative gap about 6.47e−14. This matches the G30 value in [Degraeve and Jans, Table 9](https://www.researchgate.net/publication/220243977_A_New_Dantzig-Wolfe_Reformulation_and_Branch-and-Price_Algorithm_for_the_Capacitated_Lot_Sizing_Problem_with_Set_Up_Times). G30b uses different processing times. The canonical input SHA-256 is `b555837e49ab7e22f7e8829a98c7ad5f227155aa14a9df67a4fc4649d3aab233`. This is a formulation check only. No benchmark was added to a study.

~~~sh
.venv/bin/python -B -m clsp.pilot03.g30 ~/Desktop/data/test0330
.venv/bin/python -B -m unittest discover -s tests -v
~~~

Tests use temporary study roots and mock the MLX client. The local historical regression requires verified originals 005 and 008. Gurobi must be licensed for the models being checked.
