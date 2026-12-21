# Studio v2 verification · 20 December 2026

[Researcher handover](README.md)

## Robot workspace update

The updated local suite passed all 93 Python tests. The browser suite passed with temporary studies and a loopback model stub. It verified that the same canvas and typed draft survive workspace switches, explored both designs, checked demo launch blocking, exercised preflight editing, expanded and reset the scene, and tested reply restoration, mobile controls, manual navigation and the WebGL fallback. The page served on port 8765 matched the revised static files. No live model call was used for this check.

## Initial v2 checks

| Scope | Observation |
|---|---|
| Local checkout | 92 Python tests passed, zero skips. Eight additional read-only audit checks passed with SciPy provided outside the project environment. |
| Clean Git staging copy | 101 proposed files, excluding ignored stores and using the committed notebook. 88 tests passed and four data-dependent checks skipped. The skips cover local archive verification and corruption checks, the historical study manifest and the local case list. All four passed in the full checkout. |
| Standard-library demo | Python with site packages disabled loaded both walkthroughs. Chrome exercised Home, both worked examples, equations and Guide. No private inputs, MLX server or licence needed. |
| Free text | A temporary loopback HTTP stub received a greeting, vector and planning request as single messages. Tests checked whitespace, both model families, default override omission, hidden reasoning removal, safe display of markup and no study files. |
| Experiment 01 | Synthetic one-round runs with different models each sent 3 generations and 9 repairs. Real Gurobi solved the small fixtures and computed IIS and distortion evidence. Reloading the manager recovered distinct runs, exports and unchanged parent hashes. The separate 18-request generation-only pilot opened no repairs. |
| Experiment 02 | Two independent 54-slot technical pilots with a stub, synthetic fixtures and a substituted comparison frame. Reopening and repeating preserved parent hashes. A separate three-slot test substituted a fixed synthetic allocation and intercepted the final statistical report to check review, freeze, explicit launch and reference gates. The historical label function was forbidden in that test. |
| Full statistical rehearsal | The existing network-disabled mock engine completed 2,268 of 2,268 synthetic slots. Zero connections, one ambiguous slot consumed without replay, one simulated transport failure and a simulated cutoff. The engine produced the full confirmatory report and review export on synthetic data. This exercises the analysis separately from the reduced Studio gate test. |
| Recovery and guards | Pause, interrupted generation, uncertain delivery, lease contention, stale settings, duplicate launches, modified ID, model mismatch, occupied port, offline service, invalid limits, unsafe paths, unknown actions, wrong origin and oversized JSON. Earlier manual and Controlled v1 regression tests passed. |
| Browser | Headless Chrome exercised a synthetic Formal-01 parent → Qwen repeat, an Experiment 02 pilot with GPT-OSS high, reload during execution, Results, comparison, 390-pixel viewport, 3D interaction and static fallback. |
| Responsiveness | Same text field and viewport in headless Chrome with software WebGL. Each setting used 36 input-to-next-frame measurements with four warmups discarded. Median was 16.7 ms with 3D on and 16.8 ms off. This single-machine check cannot establish performance on other GPUs. |
| Evidence | Formal-01 crosscheck and follow-up verifiers and both matched model pilot bundle verifiers passed. The six historical run summaries and all six paper links resolved locally. All 15 Phase I bundle checks passed. |
| Source integrity | All 58 maintained Python modules have module docstrings. The common model builder, both design modules and Experiment 02 solver match the pre-edit bytes. The paired solver result helper additionally reports Gurobi work. Syntax, import checks on Studio modules and Git whitespace checks passed. |

## Baseline and limitations

The private rollback copy preserves the original Git checkout, ignored assets, untracked code and manifests. All 9,303 protected hashes and 24 historical source hashes matched that tree. During development the active notebook acquired execution output and the manual workflow appended rows to two history files. The working protected manifest therefore matches 9,301 of 9,303 files at the verification point. Both files retained their entire original byte prefixes. The notebook and new manual evidence were left alone. No historical hash was rewritten.

Compared with the historical source list, eight development files differ. These are `.gitignore`, `docs/experiment-02.md` and Experiment 02's `__init__.py`, `engine.py`, `forecast.py`, `inference.py`, `offline.py` and `report.py`. Use the original tree for exact historical replay. The development version records its own run identity.

The fake model server exercises HTTP and request selection. It substitutes the tokenizer, model receipt and memory target. Live template behaviour, weight loading, real throughput, model memory, long-job stability, licensing for larger solves and end-to-end execution with the private population remain hardware checks. The demo and browser suite never target the research MLX listener. No real reference was selected and no real study was launched by this implementation.

## Single-request MLX launcher verification · 20 December 2026

On the Apple M3 Max with MLX 0.32.5 and MLX-LM 0.32.2, the updated Studio launcher served Qwen3.6-35B-A3B-4bit using the same snapshot as the interrupted run. The server receipt and preflight recorded `single-request-v1`. The updated Python suite passed 97 tests. Browser checks passed, including a simulated worker outage with the correct model still listening and a subsequent recovery.

A synthetic request outside the experiment reached 24,576 completion tokens in 348.08 seconds. It used a 19-token prompt, thinking enabled, temperature 0.3, no sampling seed and a test-only bias towards a filler token to exercise the full budget. The expected finish reason was `length`. Peak sampled process RSS was 7,669,366,784 bytes. The same worker subsequently passed a shorter load check, a regular text request and an unbiased JSON arithmetic check with thinking enabled. The last request used 311 completion tokens and finished with `stop`. The health endpoint returned HTTP 200.

The full-budget check measures decoding stability for one long sequence. It cannot measure scientific repair quality or establish reliability over 150 generations. The six files in the interrupted Studio run retained their original hashes. A preview of Repeat preserved the settings and returned zero blockers. No new study was launched. See the [hardware check instructions](README.md#check-the-mlx-worker).
