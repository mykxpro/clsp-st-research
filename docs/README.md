# Research guide

| Workflow | Guide | Implementation |
| --- | --- | --- |
| Experiment 01 · Generation and repair | [Follow one case](pipelines.md#experiment-01--follow-one-case) | [Paired repair](../clsp/pilot03/) |
| Experiment 02 · Generation and originality | [Follow one configuration](pipelines.md#experiment-02--follow-one-configuration) · [Protocol](../clsp/experiment02/protocol.md) · [CLI](experiment-02.md) | [Experiment 02](../clsp/experiment02/) · [Data audit](../audits/trigeiro/) |
| Pilot 03 · Paired repair | [Schedules and commands](pilot-03/) · [Feedback examples](pilot-03/feedback.md) · [Results](pilot-03/review.md) | [Pilot 03](../clsp/pilot03/) |
| Manual and Controlled v1 | [Workflow](baseline/) · [Pilot 02 schedule](baseline/controlled-v1-pilot-02.csv) · [Example prompt](baseline/controlled-v1-6x15-high.txt) | [Notebook](../notebooks/clsp_st_experiments.ipynb) · [Python modules](../clsp/workflows/) |

Experiment 01 uses the Pilot 03 repair engine. Their schedules and results are separate. See the [Studio guide](studio/) for model settings, run recovery and tests.

## Working with saved studies

Studio checks the Git revision, source files and environment before resuming a frozen run. Use the original checkout and matching source snapshot to continue an earlier run. **Repeat** creates a new run under the current version.

Keep private data, reports, run folders and model receipts on the research machine. The [web interface](../web/) reads saved studies through the [Studio server](../clsp/studio/server.py).
