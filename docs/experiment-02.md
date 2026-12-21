> This runbook documents the original fixed-profile CLI. Use the [Studio v2 handover](studio/README.md) for new multi-model runs. The two workflows have separate launch and recovery paths.

# Experiment 02 · Local runbook

Protocol v3, 19 December 2026. A separate CLI leaves the legacy notebook, web studio, Formal-01 and both repair workflows unchanged. The design has three conditions, 108 settings and seven matched rounds. Each scheduled slot gets at most one model attempt. This guide grants no authority to run later phases.

## Setup and Phase I

Use the existing research Mac and project environment. All commands are for zsh. Define these variables and the helper in each new terminal.

~~~zsh
# Run from the repository root.
export HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
PY="$PWD/.venv/bin/python"
ENDPOINT=http://127.0.0.1:8080/v1/chat/completions
RUNS="$PWD/runs/experiment-02"
REPORTS="$PWD/reports/experiment-02"
experiment02() { "$PY" -B -m clsp.experiment02 "$@"; }
~~~

Use the installed packages recorded in reports/experiment-02/phase-I/preflight.json. MLX-LM 0.32.2, its exact server source, and the nine-file GPT-OSS snapshot are pinned. Run on the same Python, macOS and hardware. Reproducing elsewhere requires reviewed environment changes. Local assets include the data/testNNNN tree, ~/Desktop/testdata, audits/trigeiro/source.py and reports/trigeiro-audit including the final schedules. TTM_SOURCE can redirect the conversion archive. TTM_DATA can redirect the PRNs, with all mounted candidate trees required to match. Keep the datam and datab archives separate. A Git-only checkout lacks required private assets.

~~~zsh
experiment02 --help
experiment02 inspect
experiment02 verify-data
"$PY" -B -m unittest discover -s tests -v
experiment02 preflight
experiment02 dry-run mock-reproduction-01
experiment02 verify-run mock mock-reproduction-01
experiment02 export mock mock-reproduction-01 --confirmatory
~~~

Use a fresh mock ID for each rehearsal. No live transport is constructed. Synthetic cases and small integration tests need a Gurobi licence. Preflight uses the pinned tokenizer, the local MLX rendering function and one bounded 30-product synthetic solve. It never loads weights for generation or connects to a server. An unverified server produces a diagnostic with a null live limit. This is a successful offline check only. Exit 0 means the requested operation completed. A missing permission, failed check, lock conflict or manual pause exits nonzero. Read the message and preserve evidence. Default invocation only displays argument guidance.

## Phase P · Future commands only after separate permission

Stop any existing service on port 8080 in its own terminal when safe. The dedicated launcher must own this port. Keep that terminal open. Run the setup above, then in terminal one run only

~~~zsh
"$PY" -B -m clsp.experiment02.serve --serve-local
~~~

The launcher loads the pinned local path with caching off and concurrency one, sets the study model alias, checks the low-effort renderer and enforces a conservative 16,384-token input-plus-output ceiling. It uses private hooks of the pinned MLX-LM version. No warm-up generation. The ordinary MLX command cannot attest these settings. Do not send other requests to this server. In terminal two, after setup and loading, run

~~~zsh
experiment02 inspect
experiment02 preflight
experiment02 pilot plan p02-tech-v3 --authorize-pilot-plan
PILOT_SHA=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "$RUNS/pilot/p02-tech-v3/archive.json")
experiment02 verify-run pilot p02-tech-v3
~~~

Check that inspect says pinned, preflight shows context_verified true and the archive digest equals the returned digest. Deployment checks write reports/experiment-02/deployment.json. Stop on any error. The following is the only initial pilot generation command.

~~~zsh
experiment02 pilot run p02-tech-v3 --manifest "$PILOT_SHA" --endpoint "$ENDPOINT" --execute-pilot
~~~

Up to 27 calls per wave and 54 in total. The first call is retained. A durable wave gate checks coverage and integrity and pauses for missing usable output across a size or all cutoffs in a cell. No historical pilot examples, hypotheses, replacement generations, repair, IIS or transition to formal work. Obtain reports after completion or a pause.

~~~zsh
experiment02 pilot report p02-tech-v3
experiment02 export pilot p02-tech-v3
~~~

Use the printed subdirectory under reports/experiment-02. Read report.md, flow.csv, pilot.json, forecast.csv, diagnostics.csv, solver.csv and resources.csv. Scope 0 combines waves. Include all anomalies and at least one successful comparison in each available arm-size cell in manual review. The private journal links each raw final answer to its canonical solver input and independently checked evidence. Only the allowlisted review.zip is intended for sharing. No automatic decision authorises launch.

### Recovery

Never create another run to cover lost calls. Preserve the entire run directory, including SQLite companion files, with no active writer. Stop the launcher with Ctrl+C between calls. After a restart, repeat setup, launch, inspect and preflight, then restore the original digest from archive.json and verify it against the original plan receipt. Do not rerun plan or freeze.

~~~zsh
experiment02 verify-run pilot p02-tech-v3
experiment02 validate pilot p02-tech-v3 --finish-saved
experiment02 pilot resume p02-tech-v3 --manifest "$PILOT_SHA" --endpoint "$ENDPOINT" --execute-pilot
~~~

These are separate decisions. The first command checks saved evidence, the second can finish already received answers without MLX inference, and the third requires authorisation for remaining calls. Use run for zero dispatches and resume once an intent exists. Missing receipts are ambiguous. First investigate the endpoint and any recoverable evidence. Only after explicit review of the affected stop, append --reviewed-incident to the relevant resume or finish-saved command. This can consume a lost answer as failure without replay, acknowledge a wave review, or log a repeat of an interrupted optimisation under the original limits. A saved solve is reused only for its own slot. A mismatch between durable dispatch markers and the database, changed provenance, invalid verified solution or wrong deployment requires investigation. Never delete markers, bypass checks or edit the ledger. An interrupted allocation before sealing requires manual recovery from the preserved seed and a scientific review. A new protocol version requires new explicit authority.

### Optional solver calibration · Separate permission

~~~zsh
experiment02 pilot calibrate-solver --execute-calibration
~~~

Only if interrupted, use

~~~zsh
experiment02 pilot calibrate-solver --execute-calibration --resume --reviewed-incident
~~~

No MLX. Three solver-only stress cases X12429a, X22429a and X32429a, 300 seconds per job with checked incumbent start and no short WorkLimit. Keep runs/experiment-02/pilot/calibration separate. Each job stores the initial evidence digest and incumbent. Result records contain solver progress at the first available MIP callback at or after 60 seconds, elapsed time, memory samples, status and bounds. A null progress sample indicates no suitable callback. These difficult cases do not estimate the eligibility rate.

## Phase F · Future formal authorisation required

Review the completed pilot and all outstanding decisions. Export its final report before copying the template. With setup variables defined, run

~~~zsh
PILOT_HEAD=$(experiment02 verify-run pilot p02-tech-v3 | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["head"][:16])')
cp -n "$REPORTS/pilot/p02-tech-v3/$PILOT_HEAD/decision-template.json" "$RUNS/formal-decision.json"
~~~

The researcher must record a rationale, confirm pilot_reviewed and no_open_faults and supply numeric serial_hours, offline_hours and disk_bytes. Reserve at least the slow elapsed scenario in hours, the offline ceiling at the selected cap, and projected storage with backup plus two offline proxies. Set the offline cap in seconds and Boolean start decision. work_limit stays null and the client inactivity timeout is 1,200 seconds. Keep the actual review outside the source tree in the ignored runs directory. An incomplete pilot, BLOCKED verdict, missing elapsed scenario or unresolved incident precludes freeze. A REVIEW verdict requires a documented resolution. No silent code changes between stages.

After separate approval for the real draw, with the dedicated server running

~~~zsh
experiment02 preflight
experiment02 formal freeze e02-formal-v3 --authorize-draw --decision "$RUNS/formal-decision.json"
FORMAL_SHA=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "$RUNS/formal/e02-formal-v3/archive.json")
experiment02 verify-run formal e02-formal-v3
~~~

The freeze makes the sole real assignment. Compare the digest against the receipt and archive the complete sealed directory before launch. The initial command is

~~~zsh
experiment02 formal run e02-formal-v3 --manifest "$FORMAL_SHA" --endpoint "$ENDPOINT" --execute-formal
~~~

For an interruption only, follow the recovery instructions and use

~~~zsh
experiment02 formal resume e02-formal-v3 --manifest "$FORMAL_SHA" --endpoint "$ENDPOINT" --execute-formal
~~~

### Analysis without inference

~~~zsh
experiment02 verify-run formal e02-formal-v3
experiment02 validate formal e02-formal-v3
experiment02 score formal e02-formal-v3
experiment02 analyse formal e02-formal-v3
~~~

Verify-run, validate and score share the strict replay path. They reparse, recheck saved plans and recompute scores without solving. Add --finish-saved only to validate when deliberately completing missing work. The descriptive report is valid for partial collection. Only after all 2,268 terminal records reconcile, run

~~~zsh
experiment02 analyse formal e02-formal-v3 --confirmatory
experiment02 export formal e02-formal-v3 --confirmatory
~~~

Read coverage and request flow first. Then use inference.json for H1 qualified B−A in percentage points, H2 scorable B credit minus 0.20 and H3 paired B−C credit. Positive H3 favours lower resemblance in C. Report C−B yield and scorability beside H3. Confirmatory decisions use positive direction and Holm-adjusted two-sided p ≤ 0.05. Keep sensitivity bounds distinct from percentile intervals. Attribution credit does not identify copying. A is the negative control. The local dictionary explains the feature tables, censoring, missing values and exploratory maps.

## Phase R · Separate solver budget

After authorisation for planning on completed formal evidence, without MLX

~~~zsh
experiment02 references plan e02-formal-v3 --manifest "$FORMAL_SHA"
BUDGET_SHA=$("$PY" -c 'from clsp.experiment02.design import digest,read; from pathlib import Path; import sys; print(digest(read(Path(sys.argv[1]))))' "$RUNS/formal/e02-formal-v3/references/budget.json")
~~~

Review the job count, settings, projected hours and digest. Only after explicit budget approval

~~~zsh
experiment02 references run e02-formal-v3 --manifest "$FORMAL_SHA" --budget "$BUDGET_SHA" --execute-references
~~~

Only if interrupted

~~~zsh
experiment02 references resume e02-formal-v3 --manifest "$FORMAL_SHA" --budget "$BUDGET_SHA" --execute-references
~~~

Add --reviewed-incident only after reviewing an interrupted job. Rerun formal export with --confirmatory to include the new solver evidence. Preserve the separate first-attempt classifications. Never send the restricted allocation, seed ledger, raw prompts, saved study database, licence, model weights, environment or local logs outside the research machine.
