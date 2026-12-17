# Pilot 03 review · 17 December 2026

**Recommendation.** Use 3×5 for the formal design, subject to the researcher's final choice. It yielded nine distinct structurally valid instances in nine requests and took 10.2 seconds per request on average. At 6×15, six of nine were valid and distinct, with 17.5 seconds per request. The selection uses yield, diversity and compute time. Neither pilot contributes observations to the formal analysis. No formal case was generated for this review.

## Generation pilot

Source · `research_runs/p03-generation/state.json` · seed 20261217 · GPT-OSS 20B · Low requested · 0.6 temperature · 8,192 completion tokens. Each of the six cells had three scheduled calls. All 18 request IDs were distinct. All stored prompts, settings and hashes matched their schedule. The six saved feasible plans passed independent checks. All nine infeasible cases had verified IIS files.

| Prompt | Size | Valid / started | Feasible / solved | In band / valid | First-period short | Mean seconds |
|---|---|---:|---:|---:|---:|---:|
| G-A | 3×5 | 3/3 | 1/3 | 0/3 | 1 | 7.7 |
| G-B | 3×5 | 3/3 | 2/3 | 1/3 | 0 | 9.5 |
| G-C | 3×5 | 3/3 | 0/3 | 1/3 | 1 | 13.4 |
| G-A | 6×15 | 3/3 | 2/3 | 0/3 | 1 | 7.6 |
| G-B | 6×15 | 2/3 | 1/2 | 0/2 | 1 | 9.3 |
| G-C | 6×15 | 1/3 | 0/1 | 0/1 | 1 | 35.5 |

**Joint generation success was 0/18.** Both in-band instances, g004 (89.96%) and g005 (90.57%), were infeasible despite positive first-period margins. Five of nine infeasible originals had mandatory first-period shortages. The remaining four show why checking only period one cannot guarantee feasibility.

All three generation failures occurred at 6×15. g001 lacked a parseable final answer despite a stop finish. g002 had a demand row of the wrong length. g014 reached the 8,192-token limit and took 89.0 seconds, raising the large-size mean. These cases stay in the scheduled denominator.

Four structurally valid outputs missed the requested input ranges. g005, g006 and g011 contained demands below 10. g013 used unit production times above 3. Preserve them and their range flags. Structural validity, satisfying the requested ranges and attaining 89–91% utilisation are separate measures.

## Historical repair pilot

Source · `research_runs/p03-history/state.json` and its seven independent reference results. Seven distinct originals each received three feedback treatments. Each branch stopped at first feasibility or three counted calls.

| Arm | Recovered | Joint | First call recovered | Calls | Token stops |
|---|---:|---:|---:|---:|---:|
| A · Basic | 6/7 | 1/7 | 6/7 | 9 | 0 |
| B · Raw IIS | 7/7 | 1/7 | 5/7 | 11 | 0 |
| C · Enhanced | 6/7 | 2/7 | 2/7 | 14 | 0 |

Enhanced and Basic both succeeded on five originals. Each alone succeeded on one. Raw IIS recovered every original, but only one repair was also in band. All seven had a proven in-band reference. These counts are descriptive. Seven paired cases give little precision for comparing methods.

## Before launch

The suggested design uses 50 shuffled blocks of G-A, G-B and G-C for 150 fresh generation requests. Keep the existing shared ranges and settings for comparability. Record the chosen size and settings before starting. Include every proven infeasible original in repair, reporting initially in-band and off-band groups separately. At 3×5 the pilot supplied six infeasible originals, only two already in band. The number of independent eligible pairs and discordances in the formal study remains unknown. The pilot cannot establish power or predict a winning arm.

Use [Studio results](http://127.0.0.1:8765/pilot03.html?kind=pilot) or the [formal design preview](http://127.0.0.1:8765/pilot03.html?kind=formal). See the [study guide](pilot03.md) for recovery, export and analysis definitions.
