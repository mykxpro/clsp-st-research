# How an LLM request becomes a lot-sizing benchmark

A factory makes multiple products on one machine. Starting production of an item consumes setup time and incurs a setup cost. Producing early can avoid a future setup, but stock held between periods costs money. The capacitated lot-sizing problem with setup times (CLSP-ST) asks how much to make and when, subject to limited machine time.

The research studies two different decisions. Experiment 01 asks whether a model can repair an infeasible instance while keeping the requested utilisation. Experiment 02 asks whether showing a numerical example improves generation and how closely the output resembles that example.

## What goes into the model?

| Action | The language model receives | It returns | What happens next |
|---|---|---|---|
| Test the Pipeline | Only the message you type | Free text, which may include numbers or JSON | Read the response and inspect usage |
| Generate a benchmark | Task description, numerical rules and required output fields | A numerical instance | Python checks the data and builds a mathematical model for Gurobi |
| Repair a benchmark | Original instance, current capacities, feedback and attempts for that branch | A replacement capacity vector | Python preserves the other fields and checks the new instance |

The smoke test checks communication with the model. A request for five products and three periods can receive a prose answer. A benchmark run needs explicit numerical data so that a solver can evaluate it. The LLM supplies the data. Python defines the equations. Gurobi searches for a schedule.

## Experiment 01 · Follow one case

### 1. Generate

Formal-01 used three products, five periods and 50 requests per prompt style. G-A is conversational, G-B structured and G-C mathematical. The same domain instructions and output format follow each prompt. The model receives the schema and fills in the numbers.

The following **synthetic teaching example** uses just two products and two periods so the arithmetic fits on one page. It is separate from the recorded results.

```json
{
  "num_products": 2,
  "num_periods": 2,
  "demand": [[40, 50], [45, 45]],
  "capacity": [90, 110],
  "production_time": [1, 1],
  "setup_time": [5, 5],
  "setup_cost": [100, 150],
  "holding_cost": [1, 2],
  "initial_inventory": [0, 0]
}
```

Rows of demand represent products. Columns represent successive periods. The first product needs 40 units in period 1 and 50 in period 2. Capacity has one entry per period. The other arrays have one entry per product.

### 2. Check the data and solve

Python checks the returned object, keys, shapes, numbers and applicable rules. A malformed response cannot establish infeasibility. For a usable instance, Gurobi checks whether a production plan exists.

The example needs 180 units of production time and has 200 units of total capacity. Nominal utilisation is 90%. Yet period 1 needs 40 + 45 units of processing and two setups of 5 each. It needs 95 time units and has only 90. With no starting stock or backlogs, the shortage proves infeasibility.

### 3. Repair each proven infeasible original

Each eligible original enters three separate branches. These letters describe **repair feedback**, independently of the generation prompt style.

| Branch | Information supplied |
|---|---|
| A · Basic | Infeasibility status |
| B · Raw IIS | Status and Gurobi’s irreducible inconsistent subsystem, a minimal conflicting set of constraints or bounds |
| C · Enhanced | The same IIS plus cumulative capacity margins, first-period requirements and the admissible total capacity interval |

The model may respond with `{"capacity":[95,105]}`. Python checks the vector, fixes all other values and rebuilds the model. Each branch has up to three counted requests. It stops at first verified feasibility, even if the utilisation target is missed. A branch never sees another branch’s history or the offline reference.

### 4. Compare the outcomes

| Period capacities | Feasible | Nominal utilisation | Largest relative capacity change | Minimum schedule cost |
|---|---|---:|---:|---:|
| Original [90, 110] | No | 90.00% | 0% | — |
| Increase [110, 110] | Yes | 81.82% | 22.22% | 500 |
| Redistribute [95, 105] | Yes | 90.00% | 5.56% | 500 |

Both repairs allow production exactly when due, with four setups and zero holding cost. Their costs agree, but only the second meets the 89–91% target. Period 1 must gain at least five units, so a change of at least 5/90 is unavoidable. Redistribution achieves this lower bound.

**The offline repair reference** chooses positive integer capacities $C'_t$ that permit a feasible schedule and minimise the largest relative change. For original positive capacities $C_t$ and production workload $W$, it solves

$$
\min \delta \qquad
|C'_t-C_t|\leq \delta C_t, \qquad
\left\lceil W/0.91\right\rceil \leq \sum_t C'_t \leq \left\lfloor W/0.89\right\rfloor.
$$

The reference uses the production constraints below with the new capacities. Its setup link uses remaining demand as the production bound because capacities are now variables. Its objective is distortion. The ordinary production model minimises cost.

## Experiment 02 · Follow one configuration

A configuration determines product count, demand variability, nominal time between orders, setup-time level and target load. All cases span 20 periods. The design supplies the capacity, so the model cannot choose an easier capacity.

For $N$ products, setup-time level $s$, time between orders $\tau$ and target load $u$ expressed as a fraction, protocol v3 sets each period’s capacity to

$$
C=\left\lfloor\frac{90N\left(1+s/(100\tau)\right)}{u}\right\rfloor.
$$

For 10 products, setup-time level 11, one period between orders and a 75% target, the prompt specifies 1,332 units per period. The target is a design input. Achieved production-only utilisation can differ.

1. **Construct three messages.** A gets the natural-language task and output rules. B also gets one numerical example. C gets the same example and an explicit originality instruction. Each receives one attempt. There is no repair stage.
2. **Separate technical pilots from the formal design.** Each matched model pilot used nine settings, three conditions and two rounds, giving 54 requests. Examples were synthetic. The formal design uses 108 groups of five historical instances. Seven matched rounds per group with three conditions give 2,268 scheduled attempts. One randomly selected member supplies the example for B and C in each group. The other four remain hidden. Neither the reference solution nor its objective is included.
3. **Validate.** Check delivery, structure and numerical requirements separately. Send every solver-ready instance to Gurobi, including those outside the prompt rules. In v3, stage one has a six-second or 1.5-work-unit cap. Unresolved cases receive a fresh second solve with limits of 35 seconds or 12 work units. Each stage stops at its first applicable limit.
4. **Qualify.** A first attempt needs valid delivery and structure, specification compliance, a verified feasible plan and physical distinctness from the 540 historical cases. Changing costs alone does not establish physical distinctness. Divide qualified cases by all scheduled attempts. Report proven optima separately.
5. **Measure resemblance in the formal study.** Compare every scorable demand matrix with all five historical candidates, including outputs that fail feasibility. Match product rows to minimise absolute differences, keep periods fixed and divide by the combined demand total. The shown example earns one point if uniquely nearest, $1/k$ for a tie among $k$ nearest candidates and zero otherwise. Under uniform assignment and no effect of the selected reference on output or scorability, expected credit is 20%. Excess similarity equals the mean distance to the four hidden records minus the distance to the shown record.
6. **Interpret.** Compare B with A on qualified yield, B with the 20% expectation on resemblance, and B with C on jointly scorable rounds. Report missing scores and coverage. Runtime, gap, diversity and instance-space coverage describe further aspects of benchmark quality.

A later offline solve can improve a feasible schedule or prove its cost optimal for the unchanged instance. It cannot retroactively change the first-attempt outcome.

## The production model used by Gurobi

For product $i$ and period $t$, demand is $d_{it}$, processing time per unit is $p_i$, setup time is $s_i$, setup cost is $f_i$, holding cost is $h_i$ and available machine time is $C_t$. Production $x_{it}$ and end stock $I_{it}$ are continuous and nonnegative. The binary variable $y_{it}$ activates a setup.

**Minimise total setup and holding cost.**

$$
\min \sum_{i,t}(f_i y_{it}+h_i I_{it})
$$

**Meet demand on time.** Opening inventory is provided by the instance and is zero in these experiments.

$$
I_{i,t-1}+x_{it}=d_{it}+I_{it} \qquad \forall i,t
$$

**Charge production and setups against the same machine.**

$$
\sum_i(p_i x_{it}+s_i y_{it})\le C_t \qquad \forall t
$$

**Require a setup for positive production.** For fixed capacity the implementation uses

$$
x_{it}\le \max\left(0,\frac{C_t-s_i}{p_i}\right)y_{it} \qquad \forall i,t.
$$

Experiment 02 explicitly adds $I_{i,T}=0$ for every product. The common builder used for ordinary Experiment 01 solves has no explicit closing-stock equality.

**Read the resource measures separately.** Nominal utilisation is $W/\sum_t C_t$, with $W=\sum_{i,t}p_i d_{it}$. Actual machine utilisation uses scheduled production and setups, $\sum_{i,t}(p_i x_{it}+s_i y_{it})/\sum_t C_t$. A feasible schedule supplies an attainable cost. A solver proof is needed to call that cost optimal.

## Where the implementation lives

Open the [Studio handover](studio/README.md) for deployment, run storage and replay. Paths are relative to the repository root. Historical runs can use archived versions. Consult each run’s manifest for the original settings.

| Question | Source |
|---|---|
| Where does Studio receive requests? | `clsp/studio/server.py`, `web/studio.js`, `clsp/studio/api.py` |
| How are MLX settings and replies handled? | `clsp/studio/models.py`, `clsp/experiment02/inference.py` and the earlier `clsp/llm.py` |
| How do repeat, pause, recovery and exports work? | `clsp/studio/runs.py`, `clsp/studio/adapters.py` |
| Which UI handles manual or Controlled v1 cases? | `web/index.html`, `web/app.js` |
| Where are the generation and repair prompts? | `clsp/pilot03/design.py`, `clsp/workflows/generate.py` |
| What executes and records Experiment 01? | `clsp/pilot03/study.py`, `clsp/pilot03/analysis.py` |
| Where are the fixed model and the separate repair reference? | `clsp/solver.py`, `clsp/pilot03/solver.py` |
| How does Experiment 02 construct its conditions? | `clsp/experiment02/protocol.md`, `clsp/experiment02/design.py` |
| How does the second experiment validate and score? | `clsp/experiment02/parse.py`, `clsp/experiment02/solver.py`, `clsp/experiment02/originality.py` |
| Where are execution and analysis recorded? | `clsp/experiment02/engine.py`, `clsp/experiment02/journal.py`, `clsp/experiment02/statistics.py` |
