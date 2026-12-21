# Which historical cases can we use?

All 108 configurations qualify under the proposed rule. Each has five distinct historical demand matrices and five independently checked feasible production plans. The utilisation endpoint needs clarification before the protocol is finalised.

| Audit question | Result | Interpretation |
|---|---|---|
| Source integrity | 8,261 / 8,261 | All local PRNs match the archive |
| Phase III population | 540 instances | 108 groups of five |
| Feasibility | 540 / 540 | Checked against the original inputs |
| Proven optimality | 171 / 540 | 369 further feasible incumbents |
| Within-group demand pairs | 1,080 | No permutation-equivalent pair |
| Reconstructed capacity | 540 / 540 | Exact integer match at the design level |

## The central distinction

A label such as 95% describes how capacity was set for a group. The five members share that capacity and have different demands and costs. Consequently their measured workloads and their production plans can differ considerably. A test of design compliance and a test of realised resource use answer different questions.

> Only 12 of the 540 originals fall within one percentage point of their assigned target under the production-only definition used in Formal-01. Applying that rule here would reject 528 authentic historical examples.

## Verified scope

This is a pre-experimental assessment of converted historical inputs. No examples were chosen as experimental references. No prompts, synthetic instances, model requests or repairs were made.

## What still needs a decision

The next decision is whether controllability means reproducing a historical factor combination or achieving a measured workload. The report presents both views and keeps the distinction visible.

# Provenance and file integrity

The files came from the repository's data/testNNNN directories. The expected nested folder was absent. The audit read the files in place and used the original data archive and conversion material in the local testdata distribution.

## What was verified

The complete conversion map has 751 unique source names and 751 distinct target folders. The unmodified data.tar.bz2 member paths and SHA-256 digests match all 751 local sets of 11 PRNs. There are 211 non-X records. They passed the structural inventory and are excluded from Phase III statistics, pairing and optimisation. Neither datam nor datab was used.

The 5,940 X-series files contain 2,228,452 bytes and 2,225 distinct byte sequences. Identical files are expected for fixed inputs. Across the complete archive there are 3,078 distinct PRN contents and 751 distinct ordered numerical records. No missing PRNs, blank numeric fields, invalid numeric tokens, malformed dimensions or missing mappings were found.

| PRN stem | Shape | Meaning in the source format |
|---|---|---|
| INDEX | 1 by 3 | Products J, periods T, machines M |
| DIREKT-B | Empty here | Bill-of-material triples j, k, units of j per k |
| KAPAZ | M by T | Regular capacity by resource and period |
| P-BEDARF | J by T | Primary demand by product, in time order |
| PRODKOEF | J triples | Machine, product, production time per unit |
| RUESTZ | J triples | Machine, product, setup time |
| RUESTK | J by 1 | Fixed cost per setup |
| LAGKOST | 1 by J | Cost per unit of end-of-period stock |
| L0 and LT | Each 1 by J | Opening and ending inventory vectors |
| UEBER-KS | M by 1 | Overtime unit cost, 10,000 here |

All files decode as ASCII. The parser accepts CRLF, surrounding whitespace and the final DOS EOF byte in DIREKT-B and UEBER-KS. The empty bill of materials is valid. Machine and product indices are one-based. The triples cover each product once. Values use integer or two-place notation. Decimal parsing preserves the distinction between stored precision and integral values.

# Decoding the X-series

Sürie's conv_ttm_new.txt supplies the record-level mapping. The 1989 paper gives the factors and levels in Table 4. The association of digit positions with those factors comes from the numerical checks below. The mapping itself does not provide a complete digit legend.

| Position | Codes | Meaning and evidence |
|---|---|---|
| Prefix | X | Original Phase III family in the unaggregated archive |
| First | 1, 2, 3 | 10, 20, 30 products, verified in INDEX |
| Second | 1, 2 | Low and high demand variability, distinct supports |
| Third | 1, 2, 4 | Design time between orders in periods, cost bands |
| Fourth | 1, 2 | Mean setup time 11 or 43, two disjoint supports |
| Fifth | 7, 8, 9 | Target 75%, 85%, 95%, verified by capacity |
| Suffix | a to e | Five historical records, no treatment role |

## How membership was checked

The audit compared the set of mapped names with the full Cartesian product of allowed codes and suffixes. Every name occurs once. The mapped folders are exactly test0401 through test0940. Grouping by name without the suffix gives 3 x 2 x 3 x 2 x 3 = 108 distinct combinations. Every group has 20 periods and one resource. Each product count and target appears in 180 records.

## Example from the conversion map

X11117a through X11117e map to test0401 through test0405. Each has 10 products, low variability, one period between orders, a low setup-time level and a 75% target. All have 1,332 units of capacity per period. Their five demand matrices differ. This example illustrates the mapping only.

> A historical suffix identifies a replication. It does not establish a shared random stream, an independent seed or an experimental assignment.

The catalogue records all five folder IDs and original names per configuration. Eligibility is assessed separately so that a solver limit or a changed criterion cannot silently remove a group from the inventory.

# Demand has a distinct start-up pattern

The paper describes uniform demand with a mean of 100, zero replacement for 25% of entries in the first four periods and later compensation. The converted Phase III data show a materially different empirical profile. See Trigeiro et al., p. 358 and Table 4.

| Demand statistic | Low variability | High variability |
|---|---|---|
| Product rows | 5,400 | 5,400 |
| Positive values | 75 to 124 | 1 to 199 |
| Zeros in periods 1 to 4 | 10,847 / 21,600 | 11,002 / 21,600 |
| Zeros in periods 5 to 20 | 0 / 86,400 | 473 / 86,400 |
| Mean, first four periods | 49.48 | 49.40 |
| Mean, remaining periods | 99.53 | 99.92 |
| Overall mean | 89.52 | 89.81 |
| Pooled CV | 0.367 | 0.695 |
| Mean product CV | 0.359 | 0.688 |
| Published CV levels | 0.35 | 0.59 |

## Period means across the archive

[CHART demand]

Across 216,000 entries, 22,322 are zero. The first four periods account for 21,849 of them, or 50.58% of those periods' entries. Zeros can occur after positive demand. In the high group a numeric zero could also be a draw from the observed 0 to 199 support. The replacement mechanism cannot be uniquely identified.

## Dependence over time

Mean within-instance product demand correlation is 0.343 and 0.111 in the low and high groups. Restriction to periods 5 to 20 gives -0.002 and 0.001. Pooled adjacent-period correlations within those later periods average -0.008 and 0.002. A common start-up profile explains much of the co-movement. Twenty periods provide little evidence for recurring seasonality.

# What really varies between records?

Within every group, all five records have different ordered demand, holding-cost, setup-time and setup-cost arrays. Capacity, unit production time and boundary inventories are shared. Their equality carries little information about imitation.

| Pooled field | Range | Mean | SD | Median | Distinct |
|---|---|---|---|---|---|
| Demand | 0 to 199 | 89.67 | 49.86 | 95 | 200 |
| Capacity | 973 to 5,148 | 2,473.80 | 1,088.80 | 2,408 | 54 |
| Unit production time | 1 | 1 | 0 | 1 | 1 |
| Setup time | 5 to 65 | 27.02 | 19.67 | 19 | 10 |
| Holding cost | 0.8 to 1.2 | 1.001 | 0.141 | 1 | 5 |
| Setup cost | 25 to 1,200 | 346.91 | 362.33 | 200 | 15 |
| Opening and ending stock | 0 | 0 | 0 | 0 | 1 |

## Product-level supports

Holding costs take 0.8, 0.9, 1, 1.1 or 1.2. Low setup times take 5, 8, 11, 14 or 17. High times take 21, 32, 43, 54 or 65. Their product-weighted means are 11.00 and 42.94. Average lot-for-lot setup consumption is 8.76% and 29.29% of capacity, respectively.

| Design TBO | Setup cost support | Mean f/h | TBO at 100 | Observed TBO |
|---|---|---|---|---|
| 1 | 25, 37, 50, 62, 75 | 50.20 | 0.98 | 1.04 |
| 2 | 100, 150, 200, 250, 300 | 203.79 | 1.98 | 2.10 |
| 4 | 400, 600, 800, 1,000, 1,200 | 805.70 | 3.94 | 4.19 |

The mean cost ratios are close to 50 times squared design TBO. Observed TBO uses each product's 20-period mean. Both TBO columns weight products equally. Exact per-item equality to the design level would exclude genuine records.

Statistics use population SD and linearly interpolated quartiles. The CSV separates pooled cells, each group's cells, SD of replication means within groups and variation of group means. Group summaries weight configurations equally. The pooled cells weight larger problems more heavily.

# A rule that reproduces every capacity

The original authors describe a Phase III utilisation measure based on economic order quantities and including setup time. The converted files support an exact design-level capacity reconstruction. The particular implementation below is inferred.

## Reconstructing the integer capacity

Let N be the product count, s the design mean setup time (11 or 43), tau the design TBO (1, 2 or 4) and u the target fraction (0.75, 0.85 or 0.95).

> Period capacity = floor[90 x N x (1 + s / (100 x tau)) / u]

A consistent interpretation is an average production requirement of 90 per product per period and an economic lot of 100 x tau. Dividing 90 by this lot size implies 0.9 / tau setups per period. The resulting design utilisation is 100 x 90 x N x (1 + s / (100 x tau)) / observed period capacity.

This is an empirical model of the capacity grid. Its inputs use the design mean setup level, shared by all records at that level.

For X11117 the unrounded estimate is 90 x 10 x 1.11 / 0.75 = 1,332. For X11119 it is 1,051.579. The recorded capacity is 1,051, consistent with flooring.

| Check | Result |
|---|---|
| Integer floor, exact rational arithmetic | 540 / 540 records and 54 / 54 settings |
| Nearest integer | 400 / 540 records |
| Design utilisation mean absolute target error | 0.01477 percentage points |
| Maximum absolute error | 0.07360 percentage points |
| Replace 90 by 100, hold lot size fixed | 0 / 540 within one percentage point |

## Limits of this reconstruction

The fit was discovered and evaluated on the same archive. There are 54 distinct capacity settings, each repeated ten times. A 90-unit effective workload accords with half the entries active over four periods and nearly 100 units over the remaining 16. This does not identify the original source code, precise sampling process or the cause of the discrepancy with p. 358.

The design formula contains no realised demand or product-level costs. A correct capacity can therefore coexist with poor specification compliance. Test demand, time and economic characteristics separately.

# Which utilisation does the label predict?

Each row contains 180 historical instances. Percentages are means of instance ratios. The design column uses observed capacity and reconstructed design load. The continuous column uses the demands, times and costs of each individual record.

| Target | Production | Lot for lot | Design | Continuous EOQ | Verified plan |
|---|---|---|---|---|---|
| 75% | 65.28% | 82.16% | 75.00% | 75.78% | 74.44% |
| 85% | 74.09% | 93.17% | 85.02% | 86.07% | 84.54% |
| 95% | 82.80% | 103.92% | 95.02% | 96.08% | 93.32% |

## Historical records within one percentage point

[CHART utilisation]

## What the ratios count

All empirical ratios divide resource use by total capacity. Production counts demand times unit processing time. Lot for lot adds one setup per positive item-period. A ratio above 100% can be feasible with batching. The plan column counts actual production and binary setup usage in the final checked incumbent, which may change with solver effort.

For item i with mean demand m, setup cost f and holding cost h, EOQ = sqrt(2 f m / h) and implied TBO = EOQ / m. The continuous method adds setup time times total item demand divided by EOQ. It permits fractional lots and can count more setups than there are positive periods.

> A one-point band is loose for the reconstructed design and restrictive for actual loads. Continuous EOQ and plan use each put 224 of 540 records in band. Only 148 cases meet both tests.

For the protocol discussion, verify historical capacity against the integer rule, retain production-only load for continuity, and publish empirical EOQ and plan use as separate continuous outcomes. No definition or tolerance has been adopted.

# Rounding and horizon sensitivity

The source describes the EOQ concept without establishing a unique procedure for period batching, empty demand periods or the last partial lot. These alternatives were calculated on each original record, without changing its capacities or constructing new instances.

| Setup count convention | Mean use | MAE, pp | Max error, pp | Within 1 pp |
|---|---|---|---|---|
| Fractional demand / EOQ | 85.98% | 1.69 | 11.09 | 224 |
| Cap at positive periods | 85.03% | 1.11 | 3.73 | 266 |
| Round lots up | 86.51% | 1.94 | 11.87 | 201 |
| Round lots to nearest | 85.98% | 1.68 | 11.04 | 222 |
| 20 / design TBO | 85.96% | 1.62 | 8.07 | 234 |
| Positive periods / design TBO | 84.73% | 1.27 | 4.78 | 243 |
| Demand / (100 x design TBO) | 84.75% | 1.34 | 6.04 | 233 |
| Fixed design TBO windows | 85.07% | 1.16 | 4.78 | 277 |
| Rounded item TBO windows | 85.18% | 1.18 | 4.78 | 274 |
| EOQ stockout events | 84.80% | 1.50 | 8.94 | 238 |

## Treatment of the last order

Window counts start at the next positive requirement after the previous window ends. A final short window costs one setup. Item widths are rounded to the nearest positive integer, half upward. The stockout calculation starts from zero, triggers one setup per shortage and receives enough whole EOQ multiples to cover that shortage. Only the demand workload enters its numerator. These are setup-count proxies, without a capacity-feasibility claim.

Calculated setup shares under capped EOQ average 5.19% and 16.76% for the two setup levels, close to the paper's Table 4 averages of 5.2% and 16.8%. Multiple variants yield close averages. These moments do not uniquely identify the historical estimator.

Across 540 records, the fixed design window gives the most one-point hits of the empirical EOQ variants shown, yet misses 263 originals. Selecting it after seeing the results would require a separate validation rationale.

# What the optimisation confirms

The audit calls the existing build_model function directly. The ordinary solver validator permits zero demand and decimal holding costs. The stricter Formal-01 generation validator would reject genuine historical records. No model or pipeline code changed.

## Single-machine CLSP-ST

Production x and closing stock I are continuous and nonnegative. Binary setup y is product- and period-specific. With opening inventory zero, each product must satisfy prior stock + production = demand + closing stock. Inventory can move forward. There is no backlog, setup carryover, overtime or within-period sequencing.

In each period, sum(p x + s y) must be at most capacity C. The link x <= max(0, (C - s) / p) y prevents production without setup. The objective minimises setup costs and end-of-period holding costs. No direct unit production cost is supplied. Every LT entry and every checked terminal inventory was zero. The repository has no explicit terminal equality. Positive holding costs make avoidable terminal surplus unattractive.

## Why the historical spreadsheet is separate

Trigeiro et al. describe a single-stage model without overtime or setup carryover on p. 354. Sürie's converted numbers also serve a linked-lot model that permits retained setups and paid overtime. His sol.xls gives best known values and lower bounds for that model. It does not certify our unlinked objective.

For test0401, the linked spreadsheet records 7,283.8. The unlinked model returned a certified 8,375.8. The instance is identical, the constraints differ. The inventory stores both historical fields separately from the solver results.

## Verification outside the optimiser

A separate calculation reconstructs each product's stock from cumulative production and demand, checks integrality, setup links, capacity, terminal stock and objective against the parsed source. Feasibility tolerances for this calculation are 0.00001 and the cost check uses 0.0001 absolute or 1e-8 relative. This checks the saved plans independently of model constraints. Optimality certificates come from Gurobi.

> Historical selection matters. The authors report on p. 359 that unsuccessful heuristic cases were discarded and replaced. Feasibility of this curated collection cannot estimate the success probability of an unconditional generator.

# Bounded solver validation

The preliminary panel rotated variability, TBO, setup level and suffix across the nine size-by-target cells. All nine yielded verified incumbents. Three reached optimality and the slowest solve took 2.06 seconds. Every case, including panel members, was then solved afresh in the main pass.

| Gurobi status | Main pass | After extension |
|---|---|---|
| Proven optimal | 171 | 171 |
| Verified feasible, optimality open | 360 | 369 |
| Unresolved without incumbent | 9 | 0 |
| Proven infeasible | 0 | 0 |
| Invalid plan or input | 0 | 0 |

## Optimality certificates by target

[CHART solver]

## Protocol and budget

Gurobi 14.0.0 ran three worker processes with one solver thread each, seed 17, MIPFocus 1, DualReductions 0, zero relative and absolute MIP gaps and feasibility and integrality tolerances of 1e-8. Each first solve had a limit of 1.5 work units or six seconds. Work limits can overshoot slightly at solver checkpoints.

Only the nine work-limited cases lacking incumbents received an independent restart with 12 work units, 35 seconds and Heuristics 0.65. All nine had target 95% and TBO 4. All five members of X31429 required the extension. The initial result remains available in first_pass.csv. The extension used unchanged inputs and constraints.

Median final relative gap was 0.53% across all records. The largest was 40.32% for X31419d. Only 24 groups have five optimality certificates. Requiring all five would change the target population substantially. Keep verified feasibility and optimality as separate endpoints.

# Can demand distinguish all five?

All 10,800 product demand rows are distinct. All 540 demand matrices remain distinct after row reordering, exact global rescaling or separate positive rescaling of each row. Chronological period order is always preserved. The audit found no exact physical or complete numerical duplicates.

## Distance and tie handling

For each pair, the cost of matching row i to row j is the sum of absolute differences over the same 20 periods. SciPy's optimal linear assignment minimises total cost. Divide by the combined demand of the two matrices. If both totals vanish the distance is undefined and must be flagged. A single zero matrix yields one. Neither edge case occurred.

There are 10 pairs per configuration and 1,080 in total. In 85 pairs more than one product assignment attains the minimum. The score is invariant to that choice. Nearest-neighbour ties are a separate issue. The audit compares integer ratios exactly and divides credit equally across tied nearest candidates.

| Products | Demand | Pairs | Median | Range | Median NN margin |
|---|---|---|---|---|---|
| 10 | Low | 180 | 0.0977 | 0.0855 to 0.1166 | 0.00255 |
| 20 | Low | 180 | 0.0893 | 0.0772 to 0.0991 | 0.00177 |
| 30 | Low | 180 | 0.0839 | 0.0766 to 0.0920 | 0.00118 |
| 10 | High | 180 | 0.2968 | 0.2663 to 0.3454 | 0.00580 |
| 20 | High | 180 | 0.2794 | 0.2734 to 0.2963 | 0.00467 |
| 30 | High | 180 | 0.2696 | 0.2533 to 0.2899 | 0.00459 |

## Practical discrimination

X31229 has the smallest mean within-group distance, 0.08191. Every historical query had a unique closest neighbour among the other four. The smallest gap to second place was 0.000026 and the median was 0.00291. Report the margin and excess similarity alongside ranks. Small differences can change the winning label.

A common absolute cutoff would confound regime and product count with resemblance. Use within-configuration comparisons. A second assignment on separately total-normalised matrices is included as shape_distance to reveal scale-preserving similarity.

# Reuse and statistical dependence

The equal-size search included all 48,330 pairs, of which 47,250 cross configurations. The minimum cross-group distance was 0.07630 for X31417b and X31427b. Those two distinct groups are closer than the closest within-group pair (0.07660). A nearest neighbour is evidence about relative resemblance only.

## Signals of possible stream reuse

Each ordered cost or setup vector was distinct. So were the coded setup and cost ranks and early zero masks. Ignoring product order gives 505 setup-time, 517 setup-cost and 478 holding-cost multisets. These collisions are plausible with five-value supports. Each of the 54 constant capacity vectors appears in ten records, spanning two variability groups. Unit production vectors repeat by size.

Among equal-size pairs differing in one factor, late demand correlations average -0.0018 for matching suffixes and -0.0003 for different suffixes. Early zero-mask correlations are -0.0054 and 0.0008. In all 145,530 pairs, including different sizes, the first ten rows never matched in full after mapping late demand onto 50 comparable bins. The aligned bin match rate averaged 2.01%. No first-ten early mask or combined cost/setup prefix repeated exactly.

> There is no detected reuse of complete demands or obvious aligned streams. Generator seeds, rejected draws, offsets and latent dependence are unavailable. A factorial design and unique records do not establish independent sampling.

## Leave-one-out control

Each historical query was compared with the four remaining group members. The audit enumerated every possible hypothetical reference identity, giving 540 queries and 2,160 label evaluations. Excess similarity equals the mean distance to the other three minus the distance to the labelled candidate. Mean excess is exactly zero and mean nearest credit is 25%.

These two averages are algebraic consequences of uniform labelling. They verify the implementation and do not establish statistical power. The absence of nearest ties and observed margins are empirical evidence of discrimination. No future reference was selected.

The proposed five-candidate test has a 20% expectation under uniform assignment independent of the query under the null. One assignment per group must be retained across repetitions. A rate above 20% alone does not quantify copying.

# Computational readiness

The locally cached GPT-OSS tokenizer measured serialised historical data only. Counts exclude chat wrappers, task instructions, reasoning and any other generated text. No model weights were loaded for inference.

| Products | Cells | Compact bytes | Compact tokens | Spaced tokens | Pretty tokens |
|---|---|---|---|---|---|
| 10 | 200 | 1,045-1,108 | 584-622 | 862-900 | 1,204-1,242 |
| 20 | 400 | 1,864-1,952 | 1,116-1,146 | 1,644-1,674 | 2,276-2,306 |
| 30 | 600 | 2,671-2,807 | 1,630-1,666 | 2,408-2,444 | 3,330-3,366 |

The nine-field solver representation is a sizing proxy for both a numerical example and a potential response. A compact 30-product reference plus a pretty-printed response uses up to 5,032 tokens before overhead. The cached model configuration declares 131,072 positions. Actual server limits and memory were not tested.

For a response budget of 8,192, the largest observed pretty representation leaves 4,826 tokens for all other completion content. The data support lower bounds for these particular serialisations. Successful completion budgets, failure rates and generation speed need a separately authorised pilot.

## Solver performance by size

| Products | Verified | Optimal | Median seconds | Median work | Max gap |
|---|---|---|---|---|---|
| 10 | 180 | 61 | 1.95 | 1.50 | 10.65% |
| 20 | 180 | 56 | 1.71 | 1.51 | 25.50% |
| 30 | 180 | 54 | 1.58 | 1.51 | 40.32% |

The main and extended solves consumed 842.59 summed solver seconds and 733.42 work units, excluding the panel. This is roughly 42.1 summed solver minutes for 1,620 equally costly valid inputs. Actual generated cases may be quite different. Nominal per-attempt budget ceilings are documented in the computational note.

All three dimensions fit the historical solver and local token-size checks. Operational generation readiness is untested. Keep the 30-product dimension in scope for assessment of truncation and peak memory.

# Decisions for the protocol review

The X-series is suitable as a curated, finite reference population. All 108 configurations meet the proposed eligibility criterion. The design supports studying the effect of showing a specific example. It cannot establish originality beyond the available comparison collection.

## Control the historical characteristics

Preserve one resource, 20 periods, product count, the early demand profile, unit processing, zero boundary stock, discrete cost and setup supports and the capacity level. Check the TBO and variability regimes statistically. Do not equate group labels with exact sample moments. Keep exact physical duplication distinct from demand-only similarity. Compare all historical records of matching dimension for duplicate screening.

## Keep the endpoints separate

For the proposed qualified yield, keep every scheduled request in the denominator. Preserve separate counts for malformed or missing data, specification failures, infeasibility, unresolved solves and duplicate cases. Report confirmed yield and the upper sensitivity bound if otherwise qualified unresolved cases became feasible. Require an audited incumbent for a positive feasibility label.

Measure nearest credit and excess only for measurable demand. Report this denominator for each arm and missingness by regime. A complete-case comparison can be selected by treatment. Include an all-request sensitivity analysis and show quality alongside originality. The direct condition supplies a useful unseen-label control.

## Account for assignment and repeated measures

The 108 configurations form a complete factorial grid. Treat them as fixed blocks for claims about this archive. Respect matched rounds and a shared reference label across repeats. Reference-label reassignment addresses a sharp no-reference-effect null with exchangeable labels. It does not justify a binomial test across 540 responses per arm. Retain the proposed Holm family if adopted and resolve the protocol's directional hypotheses versus two-sided test wording before data collection.

If reporting cluster bootstrap intervals, state the population assumption. Show sensitivity to size, variability, and grouping the 54 shared-capacity settings. Repeated deterministic inputs alone do not prove correlated errors. Equal-size point estimates and dependence sensitivity answer different questions.

> Review gate. Resolve the demand discrepancy, utilisation endpoint, eligibility of unresolved future outputs and token budget before moving to implementation. This audit leaves all generation and reference assignments unstarted.

# Sources and reproducibility

## Primary material examined

Trigeiro, W. W., Thomas, L. J. and McClain, J. O. (1989). Capacitated Lot Sizing with Setup Times. Management Science 35(3), 353-366. [Publisher and DOI](https://doi.org/10.1287/mnsc.35.3.353). The local seminar copy was checked on pp. 354 and 358-363, especially Table 4 on p. 361. The published design levels, demand description, selection process and EOQ concept are source claims. The digit interpretation and fitted integer rule use observations from the archive.

Sürie, C. (19 April 2002). Description of CLSPL Test Instances. Local TI_CLSPL_Description.pdf, pp. 1-4. Page 1 distinguishes data, datam and datab. Pages 2-3 describe linked setups and overtime. Page 4 defines the eleven PRNs. Companion files are conv_ttm_new.txt, data.tar.bz2 and sol.xls, first worksheet. Source hashes are preserved in sources.sha256. The paper digest appears in audit_summary.json.

The project model is clsp_model.py, build_model. Input validation uses clsp/instances.py with benchmark mode off. The model function digest and both solve budgets are in settings.json. Original data, published documents, model weights and any Gurobi licence remain outside the audit package.

## Evidence map

| Question | Principal audit files |
|---|---|
| Mapping and integrity | instance_inventory.csv, prn_checks.csv, sources.sha256 |
| Group membership | configuration_catalogue.csv, eligibility_report.csv |
| Distributions | parameter_statistics.csv, support_frequencies.csv |
| Timing and economics | period_profiles.csv, product_metrics.csv |
| Utilisation | utilisation_analysis.csv, utilisation_summary.csv |
| Solver evidence | feasibility_results.csv, panel.csv, first_pass.csv, extended.csv |
| Originality | similarity_analysis.csv, leave_one_out.csv, distance_strata.csv |
| Cross-group reuse | duplicate_analysis.csv, cross_configuration.csv, stream_screen.csv |
| Workload | json_sizes.csv, resources.csv, computational_assessment.md |

Run instructions and tests accompany the audit code. The saved plan files support full recalculation of balances, costs and resource use. This report is a dated interpretation of the measured snapshot. Recheck numerical text if inputs, solver settings or archived files change.
