# Experiment 02 · Scientific protocol v3

19 December 2026 · CLSP-ST · Generation specification · pre-run version

## 1. Does a numerical example help generation?

> Estimate whether showing GPT-OSS 20B one CLSP-ST example improves the yield of feasible, specification-compliant new instances. Then test whether an explicit originality instruction reduces resemblance to that example and at what cost to yield.

All three conditions use the same natural-language request. The historical archive supplies examples and a benchmark for comparison.

### Three conditions for the same user request

| Arm | Information provided | Comparison role |
| --- | --- | --- |
| A   Direct | Specification and output schema only | Contemporary control |
| B   Guided | A plus one numerical instance | Effect of access to an example |
| C   Guided + instruction | B plus one originality instruction | Incremental instruction effect |

**Common task.** Generate one new instance under the assigned configuration. Use identical natural-language requirements, dimensions, field definitions and output schema. Keep example formatting uniform. B and C see precisely the same numbers. A has a hidden reference label for scoring only.

**Extra instruction in C.** “Create a distinct demand pattern and independently choose the other free numerical values. Preserve the requested characteristics. Avoid copying, relabelling or simply rescaling the example.” No numerical similarity cutoff or scoring formula is revealed.

### Three confirmatory hypotheses

**H1 · Generation benefit.** B has a higher first-attempt qualified yield than A across all scheduled requests.

**H2 · Reference resemblance.** In B, the shown reference receives more than 20% of nearest-neighbour credit when compared with all five source instances from the same configuration. 

**H3 · Instruction effect.** C receives less shown-reference credit than B in matched blocks where both demand matrices can be scored. Always report the change in yield and scorability alongside this result.

### Scope and relationship to prior work

Guidance may improve yield while narrowing the range of outputs. Report the C versus B yield difference alongside resemblance, diversity and benchmark quality.

[Lu et al. (2025), OptMATH](https://proceedings.mlr.press/v267/lu25o.html) generate data from mathematical formulations and use back-translation for natural-language descriptions. Here a user request precedes numerical generation. This design tests example guidance within one fixed model and prompt family. It cannot isolate language style or generalise to every LLM.

Formal-01 remains separate. It studied smaller direct generations and a downstream repair policy. Experiment 02 excludes repair, adaptive retries and second-pass refinement. This version records the design before any Experiment 02 generation.

## 2. Seven rounds across 108 configurations

> The design contains 756 matched rounds. Each round includes one request per condition. This gives 756 requests per arm and 2,268 in total. The 108 reference assignments remain the units of randomisation for H2.

### Historical comparison set

Use the 540 converted Phase III instances in test0401–test0940. Each of the 108 configurations has five distinct historical demands and five verified feasible CLSP-ST schedules. The grid crosses three product counts, two demand classes, three times between orders, two setup-time levels and three target loads.

All five members are eligible. Restricting examples to proven optima would eliminate 67 configurations. The original authors retained cases that passed a heuristic feasibility screen. The historical archive therefore supports comparisons of retained instances, while first-attempt success is measured within A, B and C.

### Prevent leakage and order effects

Independently draw one member uniformly from each group of five before generation. B and C share that example across all seven rounds. Keep the four other records hidden in every prompt. Store the draw and seed separately. Never disclose source IDs, schedules, bounds, or objectives. Construct common instructions independently of which member is drawn.

Randomise A, B and C uniformly over three slots in every round. Randomise the order of rounds across settings. Use fresh contexts, independent seeds where supported, and the same model build, reasoning setting, sampling policy, token budget and output schema. Log tokens, latency, failures and raw responses. The B versus A effect includes the extra context length.

### How the replication count was chosen

| Rounds per arm | Requests | H1 power | H2 power | H3 power |
| --- | --- | --- | --- | --- |
| 5 | 1,620 | 81.1% | 91.2% | 74.5% |
| 6 | 1,944 | 85.8% | 93.6% | 79.6% |
| 7   Selected | 2,268 | 88.5% | 94.7% | 84.1% |
| 10 | 3,240 | 93.8% | 96.3% | 90.9% |

Planning simulations used 10,000 synthetic studies per scenario and a 10 percentage point effect for each hypothesis. Assumptions were 0.25 within-configuration correlation, 40% paired disagreement, no ties, and independent scorability of 90% for H2 and 80% of pairs for H3. These are assumptions about future outputs.

The simulation used two-sided tests at 0.05/3, the strictest Holm threshold. The entries are marginal powers. They give no guarantee of detecting all three effects together. The planning script is Experiment-02-Power.py.

## 3. Define success before observing outputs

> Qualified yield is the fraction of all 756 scheduled requests per arm that meet all four criteria on the first attempt. Report separate failure counts. Qualification alone does not measure benchmark quality.

### Four primary criteria

**1. Structure.** One parseable instance with the required fields, finite numbers and correct shapes. Apply the same predeclared lossless parser to all conditions. No rounding, correction or second generation.

**2. Specification.** Check all explicit numerical constraints, including the fixed capacity in every period. Apply the same domain rules to all arms. Distributional targets remain secondary.

**3. Feasibility.** A schedule must pass independent checks under the two-stage policy on page 4. A checked feasible incumbent satisfies this criterion without an optimality certificate.

**4. Physical distinctness.** Exclude physical copies of any of the 540 historical X-series records, including consistent product relabelling. Compare demand, processing and setup times, capacity and initial inventory. Changing costs alone does not create a new physical case. Report within-arm repetitions separately.

### Capacity supplied in every natural-language specification

Use C = floor[90 N (1 + s / (100 τ)) / u] per period. Here N is product count, s is mean design setup time, τ is nominal time between orders and u is 0.75, 0.85 or 0.95. This reconstruction matched all 540 historical capacities. The experiment evaluates generation conditional on C. Only 12 historical cases met a ±1 percentage point band under production-only utilisation. That band is excluded from qualification.

### Numerical domains for the prompt and validator

| Parameter | Rule based on the converted archive |
| --- | --- |
| Common structure | 10, 20 or 30 products, 20 periods, one machine, processing time 1 |
| Inventory | Zero initial and terminal stock, no backlogs or carryover of setups |
| Low-variability demand | Integers 75–124, with zero also permitted in periods 1–4 |
| High-variability demand | Integers 0–199, with positive total demand per product |
| Holding costs | 0.8, 0.9, 1.0, 1.1 or 1.2 |
| Setup times by s | s = 11 gives {5, 8, 11, 14, 17}     s = 43 gives {21, 32, 43, 54, 65} |
| Setup costs by τ | τ = 1 gives {25, 37, 50, 62, 75}     τ = 2 gives {100, 150, 200, 250, 300} |
| Setup costs by τ | τ = 4 gives {400, 600, 800, 1000, 1200} |

The numerical domains cover all 540 audited cases. They define this experiment’s generation task. Match the assigned factor levels. The converted archive has roughly half its early demand cells equal to zero. Do not enforce an exact share in each draw.

## 4. Keep validation and optimisation separate

> Option C uses two stages to establish feasibility. A separate offline solve can improve a reference solution. Its results cannot retroactively change first-attempt qualification or the initial difficulty measurements.

### Validation under a common Gurobi budget

| Stage | Applies to | Time limit | Work limit |
| --- | --- | --- | --- |
| 1   Initial | Every mathematically valid input | 6 seconds | 1.5 units |
| 2   Extended | Unresolved after Stage 1 | 35 seconds | 12 units |
| Offline | Verified feasible without proof | 300 s proposed | Separate policy |

Use a single thread, seed 17, MIPFocus 1, DualReductions 0, zero relative and absolute MIP gap targets, and feasibility and integrality tolerances of 1e-8. Carry over the audit settings. Stage 2 starts a fresh solve with Heuristics 0.65. Stop at a solver conclusion or the first active limit.

Use a fixed CLSP-ST formulation with continuous nonnegative production and stock, binary setups, zero opening and closing stock, and no overtime, backlogs or setup carryover. Minimise holding and setup costs. Validate every model-ready output even when it fails a prompt-specific target. Preserve all prior results and record the solver version and hardware.

### Classify the evidence for the unchanged instance

**Optimal.** Require solver proof within numerical tolerances and an independently checked schedule. **Feasible, unproven.** A checked schedule exists, but proof is incomplete. Keep its objective, bound and gap. Only the first category supplies a proven optimal reference cost.

**Proven infeasible.** Require explicit proof. **Unresolved.** No verified schedule or infeasibility proof within the validation budget. Distinguish invalid inputs, numerical errors and infrastructure failures. Investigate any failed schedule check. A missing verified schedule earns zero qualified yield.

Recompute balances, nonnegativity, setup links, capacity, terminal stock and objective. Log production time, setup time, available and unused capacity by period. Keep solver work, runtime, nodes and gaps by stage. Report Stage 1 difficulty separately from cumulative effort and offline optimisation.

### Offline references and resource planning

Preserve the best verified incumbent and strongest compatible valid bound. Optimise the exact generated data without repairs. Store each numerical instance, user request, solver evidence and schedule together. Include a self-contained problem description when releasing a benchmark record.

The recommended offline cap of 300 seconds remains provisional. At full usage, each 100 eligible cases would consume 8 h 20 min of serial solver time. The ceiling for 2,268 offline jobs is 189 serial hours. Confirm the cap, warm-start policy and hardware budget before any formal generation.

## 5. Test resemblance within a configuration

Score each readable, finite, nonnegative demand matrix of the requested shape against all five historical matrices, including infeasible cases and copies. Report each arm’s scorable fraction.

### Match products before comparing demand

Across the original periods, compute the sum of absolute differences between every generated product row and every historical product row. Use a minimum-cost one-to-one assignment to match products. Divide the minimum sum by total demand in the two matrices combined. Define the distance as zero when both totals are zero.

> d(X, R) = minimum over product permutations of Σ |X(i,t) − R(π(i),t)| divided by Σ X(i,t) + Σ R(i,t). The same permutation applies to every period.

Distances range from 0 to 1. Period order is fixed because timing affects feasibility. The assignment accounts for product relabelling. The metric covers demand only. Report rescaling and repeated outputs separately. Score valid integer demands without rounding distances before ranking.

### Two complementary measures

**Nearest-neighbour credit S.** If the shown reference is the sole closest match, award 1. If it shares first place among k tied references, award 1/k. Otherwise award 0. Ties use exact comparison for integer inputs and exact rational comparison for finite decimal inputs.

**Excess similarity E.** Subtract distance to the shown example from the average distance to the four hidden records. Positive E indicates closer resemblance to the shown example. Report the mean, interval and distribution. The rank statistic measures frequency. E measures magnitude.

**Worked illustration.** A generated case has distance 0.12 to the supplied record and distances 0.14, 0.20, 0.22 and 0.24 to the four hidden ones. It earns S = 1 and E = 0.20 − 0.12 = 0.08. These values illustrate the calculation and are not experimental observations.

**Missing-score sensitivity.** For each arm let N be scheduled calls, M missing scores and T the sum of observed credits. Any completed mean lies between T/N and (T + M)/N. For B minus C, subtract C’s upper bound from B’s lower bound and vice versa. A sign reversal under these extremes limits the unconditional interpretation.

### Why the 20% expectation holds

Under the sharp null that the particular reference selected has no effect on outputs or scorability, the five fixed credit values sum to one per scorable output. Uniformly selecting one label gives expected credit 1/5, including ties. The analogous expected excess similarity is zero. This argument requires a uniformly random reference and a common task independent of that draw.

A uses the same hidden scoring label as a negative control. Report five-way ties and demand-identical groups. A five-way tie contributes 0.20 but contains no identifying information. Pretraining exposure is unknown. A score above 20% alone cannot establish copying.

## 6. Analyse the design at the right level

Each of 108 configurations contributes seven randomised A/B/C rounds. Report per-arm counts, absolute differences in percentage points and 95% intervals. Use the complete design for yield. In similarity analyses report the exact numbers of scorable rounds and contributing configurations.

### Confirmatory tests

**H1 · B versus A.** Estimate mean qualified yield in B minus A over all requested rounds. Conditional on the C slot, swap A and B labels within each randomised round for the randomisation test. Under the sharp null that access to the example changes no yield outcomes, these swaps respect the allocation.

**H2 · B versus 20%.** Compute the mean shown-reference credit across B’s scorable outputs minus 0.20. Redraw one uniform label per configuration in each randomisation and apply the same label to all its rounds. Hold all distances fixed. This tests the sharp null of no effect of reference identity on outputs or scorability. Never redraw labels separately for the seven repetitions.

**H3 · B versus C.** Estimate mean S in B minus C using rounds with both matrices scorable. Randomly exchange B and C within each round, conditional on the A slot. This tests the sharp null of no instruction effect on the score and its availability. Positive values favour C. This contrast applies only to jointly scorable rounds. Report each arm’s missingness and the C minus B yield difference.

**Multiplicity.** Use two-sided randomisation p-values based on absolute deviations from zero, 99,999 random reallocations and (extreme + 1)/100,000. Apply Holm at familywise 5% across H1–H3. Require the predicted sign for support. Mark unestimable tests explicitly and retain the family size. Randomisation inference assumes no interference or memory across calls.

**Secondary contrasts.** Report C minus B and C minus A yield differences, including certified-optimum yield. No claim of equivalent quality is permitted from an inconclusive test. Report the B and C excess-similarity estimates with the A negative control and compare demand dispersion within each setting.

### Uncertainty, diversity and precision

Resample entire configurations with all their arms and rounds together for 10,000 percentile bootstrap draws. Label 95% intervals as unadjusted sensitivity to configuration composition. The factorial grid is fixed. These intervals do not establish population representativeness. Use the randomisation tests for confirmatory inference.

Report production-only, economic order quantity and actual schedule utilisation separately. Compare demand means, variability, early zero shares, implied time between orders and setup burden with the four hidden records within configuration. Report deviations by factor level and flag low-load cases even if feasible.

For exploratory instance-space analysis, compare pairwise dispersion and feature coverage with sample sizes matched within settings. Show all measurable outputs and qualified ones separately. Map solver work and gaps onto the same features. Pages 7–9 define the prompts, schema, decoding and pre-run checks.

Methods • [Trigeiro et al. (1989)](https://doi.org/10.1287/mnsc.35.3.353) · [Sürie conversion key](https://www.suerie.de/testsets/clspl/conv_ttm_new.txt) · [Kuhn (1955)](https://doi.org/10.1002/nav.3800020109) · [Holm (1979)](https://www.jstor.org/stable/4615733) · [Phipson and Smyth (2010)](https://doi.org/10.2202/1544-6115.1585) · [Smith-Miles and Muñoz (2023)](https://doi.org/10.1145/3572895). The five-candidate originality test is an extension for this study.

## 7. One user request, three conditions

Send one system message and one user message per call. The Markdown text blocks are authoritative. Use UTF-8 and LF line endings. Join the user blocks with one blank line. Omit unused blocks, headings and fences. Do not send condition labels. Page 8 defines the substitutions.

### System message for A, B and C

```text
You are an expert in Operations Research.
Generate benchmark instances for the Capacitated Lot Sizing Problem
with Setup Times (CLSP-ST).
There are multiple products, multiple periods and one shared machine.
Both production time and setup time consume machine capacity.
Return only valid JSON, without explanations or Markdown.
```

### Common user request for A, B and C

```text
Create one new production-planning instance for a factory making {N} products over 20 periods on one shared machine. Make it possible to meet each product’s demand by the end of each period. Production can take place early and be stored. Start and finish with zero inventory. Allow no overtime or backlogs.

The machine has exactly {CAP} time units in every period. Each unit produced takes one time unit. Whenever a product is made in a period, charge its setup time once against that period’s capacity and its setup cost once. Setups do not carry over. Holding cost applies per unit of inventory carried into the next period.

Use {VAR} demand variability. {DEMAND_RULE} Give every product positive total demand over the horizon. Aim for varied demand across products and periods. Aim for roughly half the demand entries in periods 1 to 4 to be zero and a mean near 100 units per product per period in periods 5 to 20.

For each product choose a setup time from {TIMES}, a setup cost from {COSTS} and a holding cost from [0.8,0.9,1,1.1,1.2]. Aim for a mix of these values across products. The design has a target utilisation of {PCT}% and a nominal time between orders of {TBO} {UNIT}. These labels describe how the fixed capacity and cost ranges were chosen. Keep the stated capacity unchanged.
```

### Common final user block for A, B and C

```text
Return one complete JSON object with exactly the following nine keys. Set num_products to {N} and num_periods to 20. Give demand as {N} rows of 20 numbers, one row per product in chronological order. Give capacity as 20 copies of {CAP}. Give production_time, setup_time, setup_cost, holding_cost and initial_inventory as arrays of {N} numbers in the same product order. Set every production_time to 1 and every initial_inventory to 0. Write every value explicitly. Omit schedules, code and commentary.
```

Use one leading and one trailing LF around the system text to match Formal-01. The user message has no outer whitespace. Insert the additions on page 8 between the common user request and the final block.

## 8. What changes between prompts

| Arm | User blocks in transmission order |
| --- | --- |
| A   Direct | Common request + final block |
| B   Reference-guided | Common request + example + final block |
| C   Guided + originality | Common request + example + originality + final block |

### Example block for B and C only

```text
Here is one numerical example from the same configuration.
{REFERENCE_JSON}
```

Use the same compact, one-line JSON data in B and C for all seven rounds of that configuration. Use the nine fields in page 7 order, with no spaces between tokens. Preserve original product order. Render integers without decimals and other holding costs with one decimal place. Exclude source names, IDs, solver results and the four hidden records.

### Originality block for C only

```text
Create a distinct demand pattern and independently choose the other free numerical values. Preserve the requested characteristics. Avoid copying, relabelling or simply rescaling the example.
```

### Exact replacements from the assigned configuration

| Placeholder | Substitution |
| --- | --- |
| {N}, {CAP}, {PCT} | Product count, integer capacity from page 3, and 75, 85 or 95 |
| {TBO}, {UNIT} | 1, 2 or 4 and the word period for 1, periods otherwise |
| {VAR} | low or high |
| {TIMES} for s = 11 or 43 | [5,8,11,14,17] or [21,32,43,54,65] |
| {COSTS} for τ = 1 | [25,37,50,62,75] |
| {COSTS} for τ = 2 | [100,150,200,250,300] |
| {COSTS} for τ = 4 | [400,600,800,1000,1200] |

**{DEMAND_RULE} for low variability**

```text
Use integer demand from 75 to 124 inclusive. In periods 1 to 4, zero is also allowed.
```

**{DEMAND_RULE} for high variability**

```text
Use integer demand from 0 to 199 inclusive in every period.
```

For example, the 10-product low-variability setting with τ = 1, s = 11 and 75% target receives 1,332 units per period. Insert 1332 without a thousands separator. Only the example block reveals the selected member’s data.

## 9. Use one generation policy across all arms

> Retain the Formal-01 generation settings. Verify the served model against the declared revision on the local machine.

| Setting | Generation policy for all 2,268 requests |
| --- | --- |
| Model and backend | mlx-community/gpt-oss-20b-MXFP4-Q4 on local MLX |
| Declared revision | f356f2747216d7e98fee755df25987459fc19089 |
| Temperature / effort | 0.6  /  low via extra_body.chat_template_kwargs.reasoning_effort |
| Completion limit | max_tokens = 8192 for each request, including model overhead |
| Calls and retries | One completion, max_retries = 0, no repair or tool use |
| Other sampling controls | Omit top_p, top_k, penalties and custom stops. Pin server defaults. |
| Output mode | Ordinary chat completion, no constrained decoding or JSON repair |

### Before the formal run

Log model and tokenizer hashes, template, software versions, context limit and sampling defaults. Verify the low-effort request reaches the template. Use separate random streams for reference choice, allocation and sampling. Keep the assignment schedule private. Where request seeds are unsupported, keep stochastic sampling and record that limitation.

Check the longest rendered prompt including chat overhead against the deployed context limit, reserving 8,192 completion tokens. Disable silent truncation. Historical 30-product JSON reached 3,366 tokens with indentation. This leaves 4,826 tokens for other completion content at that size. The larger task may still truncate. Do not change settings mid-run.

### Apply the same scoring rules to every arm

**Structure.** Use the final answer field. Accept surrounding JSON whitespace and arbitrary key order. Require one object, unique keys, all nine fields, finite numbers and the requested shapes. Reject code fences, additional text, missing or extra keys, strings in numeric fields and booleans. Compare values exactly as decimals. A value of 1.0 is integral. Never round a noninteger into range.

**Qualification and originality.** Count a length cutoff or failed call as zero qualified yield. For similarity, separately retain any unambiguous complete demand matrix in a parseable object that meets page 5, even when other fields fail. Do not reconstruct partial matrices. Keep infeasibility, noncompliance, duplicates and infrastructure errors distinct.

**Audit trail.** Save the user and system messages, hashes, allocation, request settings, raw final answer, finish reason, usage, latency and independent checks. Record solver evidence and resource use separately. Do not silently replace any issued request. Preserve the original records for reanalysis.

Design status • No examples were selected or requests issued for Experiment 02. The offline budget remains provisional.

