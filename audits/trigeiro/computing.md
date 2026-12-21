## Data volume and settings

Local tokenizer snapshot f356f2747216d7e98fee755df25987459fc19089 belongs to mlx-community/gpt-oss-20b-MXFP4-Q4. Tokenizers 0.23.3 read tokenizer.json directly with special tokens off. Source hash and configured maximum positions are in audit_summary.json. The solver's nine fields are serialised as JSON numbers, integral where possible. Compact uses sorted keys and no spaces, spaced uses default JSON separators, and pretty uses two-space indentation. These measurements do not entail a generation request.

All 540 historical compact objects occupy 1,028,034 bytes and 609,038 tokens. A threefold mix with the same average sizes would use roughly 3.08 MB and 1.83 million tokens for the numerical output payloads alone. Two reference-bearing arms with 1,080 inputs of the same average size would add about 2.06 MB and 1.22 million input tokens before instructions or wrappers. A future random choice need not have the same size distribution.

The first-pass local JSON checkpoints total about 9.51 MB. Three times this volume would be about 28.5 MB. Allocate additional space for final plans, logs, responses, raw text and any repeat passes. Storage consumption and inference time depend on the future retention and generation policies.

## Solver interpretation

The nine-case panel used about four wall seconds. The 540 first passes took about 245 wall seconds and the nine extensions another 40 with at most three processes. Summed solver time counts overlapping solves individually. On a similar mix, scaling elapsed solver-batch time by three gives about 14 minutes. This is a scenario, not an end-to-end forecast. Each of 1,620 valid cases at the six-second main time limit would imply about 2.7 serial solver hours. If every case also needed a 35-second extension this rises to about 18.45 serial hours. Solver checks, process startup and I/O can extend these budgets.

Run times and branch counts are censored by the work budget. Report unresolved, feasible without proof and optimal cases separately. For future comparisons, distinguish first-pass difficulty from cumulative effort after a second solve. A high incumbent gap affects objective claims even where plan feasibility is secure.

## Readiness boundary

Historical numerical content fits the declared context at all three sizes. A 30-product object alone can take 3,366 tokens when indented. A completion cap must also leave room for model-specific overhead and any reasoning. No output-token guarantee can be derived from these files. References and generated matrices should be measured separately from wrappers. No throughput, truncation probability or stochastic validity was estimated by inference.
