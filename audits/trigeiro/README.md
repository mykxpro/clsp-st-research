# Phase III historical audit

Run from the root of clsp-st-research. The reviewed source model is from repository revision 78803f23967b7b98e2278f651798438d3a975d4f. The audit imports the same build_model function from [clsp/solver.py](../../clsp/solver.py) and the ordinary input validator. It does not import an experiment runner, call an inference API, create experimental examples or write to the source dataset. The report directory is reports/trigeiro-audit.

## Reproduction

Python 3.14.10 was used. Install requirements.txt in a separate environment with access to the project imports and a working Gurobi licence. The bundled report and CSVs can be read without those dependencies. Set TTM_DATA to the parent of test0001 through test0940 if located elsewhere, TTM_SOURCE to the directory containing the original conversion files and TTM_TOKENIZER to the local GPT-OSS tokenizer snapshot folder. The latter must contain tokenizer.json and config.json. The script does not attempt a download. Leave the existing research study and source directories unchanged.

The audited defaults are ./data and ~/Desktop/testdata. The archive data.tar.bz2, conv_ttm_new.txt, TI_CLSPL_Description.pdf and sol.xls are read from TTM_SOURCE. The conversion table is authoritative for membership. The 751 original data folders intentionally have gaps outside the X-series. Files from datam, datab or their alternate conversion tables must stay separate. Source checksum paths use data/ for TTM_DATA and testdata/ for TTM_SOURCE. The original paper was read manually and its SHA-256 recorded separately. No PDF text extraction is needed for recomputation.

Use this sequence for an independent run in a fresh output directory. Commands assume the audit dependencies are installed in the active interpreter.

```sh
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export TTM_OUTPUT="$PWD/reports/trigeiro-recheck"
python3 -B audits/trigeiro/source.py
python3 -B audits/trigeiro/validate.py panel
python3 -B audits/trigeiro/validate.py plans
python3 -B audits/trigeiro/validate.py extended
python3 -B audits/trigeiro/measure.py
python3 -B audits/trigeiro/summary.py
python3 -B audits/trigeiro/test_audit.py -v
```

The panel is a separate preliminary check across all nine size and load combinations. Inspect panel.csv for compute requirements before the complete pass. The extended stage applies only to initial unresolved cases. Run any interrupted validation command again against the same directory. Checkpoints are atomic, one per solve and stage. Reuse requires the exact input, ID, model source, solver version and parameter digest. Re-running verifies feasible plans. Use a new TTM_OUTPUT to force fresh solves. Keep one writer at a time. Incompatible, malformed or changed archive data stop the inventory check. They must be investigated before a new analysis. A failed plan audit is invalid and requires investigation. Time and work limits without solutions are unresolved.

The assessment.md and computing.md templates are dated interpretations of the recorded run, including observed times. The report.py command renders these files with three data-driven charts in the PDF and accessible Markdown tables. It is not a general generator of new scientific conclusions. Run python3 -B audits/trigeiro/report.py only for a matching snapshot or after revising the text and snapshot guard. New runtimes, status counts, solution quality and incumbent usage may vary. The original report used Arial with ReportLab. Standard PDF fonts are a fallback.

## Results and conventions

- instance_inventory.csv contains all 751 sets. Filter phase_iii for the 540 under study. prn_checks.csv has one row per physical file. Its decimal columns count tokens by lexical precision, including integer machine and item indices. In parameter_statistics.csv noninteger counts nonintegral numerical values.
- configuration_catalogue.csv has one row per mapped X prefix, coded levels, observed summaries and five folder IDs. eligibility_report.csv requires a complete map, five compatible distinct demand matrices up to product permutation, and five verified feasible plans. No reference assignments are stored.
- parameter_statistics.csv contains pooled cells, cells within configurations, the distribution of means between configurations, and the distribution of within-group standard deviations of replication means. mean_position_sd averages the population SD across corresponding array positions over five members. Product position alone does not establish product identity. Undefined CV is blank. The product_metrics, support_frequencies, demand_profiles and period_profiles tables provide further detail.
- measures.csv is an intermediate file. utilisation_analysis.csv uses percentages and signed errors in percentage points relative to the label. Actual use comes from the checked incumbent. utilisation_summary.csv gives a method summary and results by target. The report specifies the interpretations and boundary conventions.
- panel.csv and panel/ are excluded from final counts. first_pass.csv and plans/ store the complete initial validation. extended.csv and extended/ hold fresh, longer solves for cases without a conclusion. feasibility_results.csv uses the final available pass. Its runtime_s and work are per final solve, cumulative_s and cumulative_work include both when applicable. gap is a fraction. The stage and ttm fields identify the checkpoint. Cost and bound refer only to CLSP-ST. clspl_best and clspl_lower in the inventory apply to Sürie's different model.
- similarity_analysis.csv supplies the exact numerator and denominator, one minimising assignment and an indicator of alternative optima. The indicator is checked by forbidding each assigned edge in turn. shape_distance reoptimises the assignment after each matrix is divided by its own positive total, then halves the L1 cost. leave_one_out.csv enumerates all four labels per historical query. Its rows are dependent. Calculate query margins once per query. No actual historical reference was selected.
- duplicate_analysis.csv groups hashes including unique records so the absence of duplicates is auditable. Physical signatures sort product tuples including demand, processing, setup and opening inventory, plus ordered capacity. Full signatures also pair the two costs with each item. Ending stock is universally zero. Positive rescaling equivalence divides integer demand by the global or row-wise greatest common divisor. reuse_summary.csv gives counts.
- cross_configuration.csv includes all equal-size pairs. Filter within=False for cross-group comparisons. The stream check compares late columns in original row order after mapping 75 to 124 onto 0 to 49 by subtraction or 0 to 199 by integer division by four. stream_screen.csv extends the alignment check to the first ten rows of all sizes. Neither screen can certify RNG independence.
- JSON sizes exclude chat overhead. settings.json records reproducible Gurobi settings. audit_summary.json provides the summary of the verified snapshot. tests.txt is the recorded test run.

## Reviewing the local ZIP

The archive contains this separate audit code, reports and solver evidence. To check transport integrity run `shasum -a 256 -c checksums.sha256` in the extracted root. For a read-only test with saved checkpoints place the audit code in the original repository and point TTM_OUTPUT at the extracted reports/trigeiro-audit directory. Run test_audit.py directly with the original inputs available. To re-run optimisation use a new directory as described above.

The source archive, publication, project code outside audits/trigeiro, model assets and solver licence are not packaged. The outputs include detailed historical results, plans and full membership. They should remain separate from any later model context to protect hidden comparisons.
