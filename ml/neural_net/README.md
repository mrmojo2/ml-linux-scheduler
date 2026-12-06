# Remaining-burst prediction model

Trains a small neural network (BurstNet) that predicts, every time a task is
enqueued, **how much longer it will run before it next blocks**. A sched_ext
scheduler assigns a time slice at every enqueue, so the plan is for it to set
the slice from this prediction.

```
procwatch capture ──► features.py ──► enqueues.csv ──► train.py ──► models/<run>/
 (raw events)          (one row per                     (BurstNet +    ├── model.ts       TorchScript
                        enqueue)                         baselines)    ├── state_dict.pt
                                                                       ├── weights.json   plain weights, for a BPF port
                                                                       ├── meta.json      features, metrics, settings
                                                                       └── graph.png      (visualize.py)
```

## Quick start

All commands are run from `ml/neural_net` with the virtualenv active
(`source ../.venv/bin/activate`).

```bash
# 1. capture labelled workloads (root needed; see procwatch/README.md)
cd ../../procwatch && make && sudo ./capture_workloads.sh -d 60 && cd -
for d in ../../procwatch/traces/*/; do python ../../procwatch/check_trace.py $d; done

# 2. build the dataset (~3 GB RAM peak, a few minutes)
python features.py ../../procwatch/traces/* -o data/enqueues.csv

# 3. train and compare against the baselines (~1 minute)
python train.py data/enqueues.csv --out models/run1
python train.py data/enqueues.csv --out models/holdout-mixed --holdout-label mixed

# 4. inspect
python predict.py models/run1 data/enqueues.csv --proc schbench
python ml_benchmark.py models/run1
python visualize.py models/run1
```

## What is predicted

A **CPU burst** is the total time a task runs from a wakeup until it next blocks
voluntarily, summed across any preemptions in between. A task blocked if, at
its switch-out, `preempt == 0` and `prev_state != 0`. Any other switch-out
leaves it runnable: it was preempted, usually because its slice ran out.

A prediction is made at each **enqueue**:
- **wakeup**: the task has just become runnable (the start of a burst)
- **requeue**: it was preempted and goes back on the queue (the middle of a burst)

The target is the **remaining burst**: the time the task will still run in this
burst, from this enqueue on. It is capped at `CAP_NS = 100 ms` (in `common.py`),
because a CPU-bound task may never block, so its remaining time is unbounded.
The model predicts `log2(min(remaining, cap))`. The loss is L1, so it predicts
the median. An error of 1.0 means the prediction was off by a factor of 2.

**Why every enqueue and not only wakeups:** a CPU-bound task wakes up once and
then runs for the whole capture. Predicting only at wakeups gave it a single
example, which the end of the capture usually cut off. In the `cpu-saturated`
capture, stress-ng contributed 36 examples instead of 102,502. Predicting at
every requeue fixes that, and matches when a scheduler actually sets slices.

**Cut-off bursts:** a burst still running when the capture ends has an unknown
remaining time. Its enqueues are kept only if at least `CAP_NS` of running was
observed after them, so the capped target is exact (the `censored` column).
The rest are dropped.

## Features

All features use only information available **at the enqueue**. They are
cheap to maintain per task in BPF:
- EWMAs use alpha = 1/2 or 1/8, which is a bit shift.
- `log2` can be approximated with an integer find-last-set.

| Feature | Meaning |
|---|---|
| `is_requeue` | 0 = wakeup, 1 = requeued after preemption |
| `log2_elapsed` | time already run in the current burst |
| `log2_n_requeue` | times preempted in the current burst |
| `log2_nr_running` | runnable tasks on the CPU it is queued on |
| `log2_sleep`, `has_sleep` | how long it slept before the wakeup that started this burst |
| `is_new` | first wakeup of a newly forked task |
| `has_waker`, `waker_same_tgid`, `waker_idle` | who woke it: a thread of the same process, or an interrupt on an idle CPU |
| `log2_weight`, `is_batch`, `is_idle_policy` | nice level and scheduling policy |
| `has_hist`, `log2_hist_n` | whether there are earlier bursts, and how many |
| `log2_prev1..3` | the last three bursts |
| `log2_ewma_fast`, `log2_ewma_slow` | EWMA of burst lengths, alpha 1/2 and 1/8 |
| `log2_ewma_absdev` | EWMA of \|burst − slow EWMA\|: how variable the task is |
| `ewma_preempted` | how often its bursts were preempted (CPU-bound tasks) |
| `log2_ewma_sleep` | typical sleep length |
| `prev_block_io` | the previous burst ended in uninterruptible (I/O) sleep |

Task names are deliberately **not** inputs. Thread names often contain IDs, and
a model keyed on names can't handle programs it hasn't seen. A task's own
history captures the same information in a general form.

`features.py` also writes bookkeeping columns that are not inputs:
`trace`, `label`, `pid`, `tgid`, `comm`, `proc` (process name), `cpu`,
`enqueue_ts`, `run_start_ts`, `run_idx`, `run_ns`, `elapsed_ns`,
`remaining_ns`, `burst_ns`, `censored`, `wait_ns` (runqueue wait) and
`sleep_ns`.

**To add a feature**, compute it in `features.py`, in `burst_features` (per
burst) or `enqueue_rows` (per enqueue). Then add its name to `common.FEATURES`.
Every feature must use only information from before the enqueue.

**Memory:** each capture is processed separately and capped at its first
`--max-switches` (default 2M) context switches. That keeps the peak around
3 GB on the largest capture.

## Evaluation

`train.py` splits each capture **by time**: the first 70% for training, the
next 15% for validation and the last 15% for testing. The test set is always
"the future". `--holdout-label` holds out whole workloads instead, to test
whether the model generalises to a workload it has never seen.

Busy workloads produce far more enqueues than quiet ones.
`--max-train-per-trace` (default 300k) randomly subsamples each capture's
training rows so that no single workload dominates. Test sets are never
subsampled.

The model is compared against:

| Baseline | Meaning |
|---|---|
| global median | one constant for every enqueue |
| prev burst | the classic SJF "last value" predictor |
| EWMA 1/2, EWMA 1/8 | the classic SJF exponential average |
| MLFQ-style | EWMA at a wakeup; on a requeue, the time already run ("a task that has run long will keep running") |
| linear | least-squares regression on the same features |

Metrics are reported for all enqueues, for **long remaining bursts**
(≥ `--long-ns`, default 1 ms), and per workload:
- `MAE log2`: mean absolute error in log2 (a factor-of-2 error = 1.0)
- `within2x`: fraction of predictions within a factor of 2 of the actual value
- `too short`: fraction of predictions more than 2× too short, the costly
  direction for a slice because it causes extra preemptions
- `R2`: R² on the log2 target

Long remaining bursts are the ones where the slice matters. A task that blocks
after 20 µs is unaffected by any slice length. `--long-weight W` weights them W
times more in the loss.

**The network is only worth deploying if it beats the baselines, especially on
long remaining bursts.** If it doesn't, that is a valid result to report.

## Deployment design: prediction tables (option B)

The model runs in a **userspace agent**. BPF cannot wait for userspace at
every enqueue: a round trip costs about 10–50 µs, while most bursts are
5–20 µs. Instead, every T ms the agent computes a **prediction table** per
task and writes it into a BPF map. At each enqueue, BPF only computes an index
and reads one entry.

`sim_table.py` replays the test set offline the way this design would see it.
It measures how much accuracy the tables keep compared with exact per-enqueue
prediction.

### What a table looks like (design E, recommended)

Some features are only decided at the enqueue itself, so the agent can't know
them in advance. BPF does know them exactly at that moment, so they **index**
the table. Every index is an integer log2 (`fls`) and a clamp, which is exact
and cheap in BPF.

| Entry kind | Indexed by | Cells |
|---|---|---|
| wakeup | sleep bucket: `clamp((fls(1 + sleep_ns) − 1 − 8) / 2, 0, 12)`, or "no previous sleep" × runqueue bin: `clamp(fls(1 + nr_running) − 1, 0, 4)` | 14 × 5 = 70 |
| requeue | elapsed bucket: same formula on elapsed ns × requeue-count offset: `clamp(fls(1 + n_requeue) − 1 − base[elapsed bucket], −2, 2)` × runqueue bin | 13 × 5 × 5 = 325 |

- That's 395 entries per task. At 4 bytes each (a slice in ns), a table is
  about 1.6 KB per task.
- `base[]` is a 13-entry global array: the typical requeue count for each
  elapsed bucket, taken from the training data. It turns the requeue count
  into a small offset, so the cell count doesn't explode.
- For each cell, the agent fills in the indexed features with the median
  training value inside that cell.
- The other inputs come from the agent's **snapshot** of the task at refresh
  time:
  - the history of completed bursts, weight and policy;
  - the wakeup context of the current burst.
- Tasks the agent hasn't seen yet use a global fallback table.

### Results (test set)

`python sim_table.py data/enqueues.csv --model models/run1` writes
`graphs/02_prediction_results/data/optionb_sim.csv`;
`graphs/02_prediction_results/fig8_table_staleness.m` plots it.

| Predictor | MAE all | within 2× | MAE ≥ 1 ms | too short ≥ 1 ms |
|---|---|---|---|---|
| BurstNet, exact features | 0.914 | 72.5% | 0.996 | 22.1% |
| table E, T = 16 ms | 1.125 | 67.1% | 1.028 | 22.3% |
| table E, T = 64 ms | 1.166 | 65.5% | 1.037 | 22.5% |
| MLFQ-style heuristic | 1.496 | 56.5% | 0.997 | 22.5% |
| EWMA 1/8 | 1.730 | 53.6% | 2.315 | 39.5% |

**What we learned while designing the table:**

- **Bucketing sleep and elapsed time costs almost nothing.** With exact
  features otherwise, MAE goes from 0.914 to 0.918.
- **Estimating the requeue count is expensive.** Long requeues go from 0.67
  to 1.03, and 86% of long enqueues are requeues. That is why design A
  (indexed by sleep and elapsed time only) is no better than MLFQ on long
  bursts.
- **A stale runqueue length hurts wakeups.** Hence the runqueue dimension.
- **Staleness mainly affects short, frequent bursts.** History changes between
  refreshes, so overall MAE grows with T. Long bursts are barely affected up
  to T = 256 ms.
- **Design D** (W = 1, 785 entries) is only about 0.01 better than E and
  twice the size.

### Agent cost

The agent only has to recompute tables of tasks that started a new burst
since the last refresh. Per 16 ms window (95th percentile in the captures):

- most workloads: 10–30 tasks;
- `messaging`: about 270 tasks.

With design E, single-threaded PyTorch takes about 0.09 ms per task. That's
1–3 ms per refresh normally (6–20% of one core at T = 16 ms), and about 24 ms
for `messaging`. Under heavy load the agent should therefore let T stretch:
accuracy changes little between 16 and 64 ms.

The agent's own CPU use competes with the workload, so it has to be part of
the benchmarks.

### Limitations of the simulation

- It ignores the agent's compute latency; T should be read as "refresh period
  + latency".
- It replays behaviour recorded under EEVDF. Under the new scheduler,
  preemptions, and therefore requeue counts, will be distributed differently.

### Running it

```sh
python export_table_spec.py data/enqueues.csv --model models/run1   # once per model
sudo ../../scheds/burst/bin/burst -p table                          # terminal A
sudo $PWD/../.venv/bin/python agent.py                              # terminal B
```

The agent opens the scheduler's maps in `/sys/fs/bpf/burst/` and writes the
global fallback table and the requeue-count offsets. Then, every 16 ms, it
recomputes the table of every task whose state changed since the last refresh.

**Speed.** The first layer of the network is split into a per-task part and a
precomputed per-cell part, so a refresh costs about 0.085 ms per changed task
(30 tasks: 2.6 ms) with the venv's OpenBLAS numpy. The system numpy, which uses
reference BLAS, is about 4× slower.

**Checks against the simulation.** On 5,000 test enqueues, task states were
rebuilt from the exact features and the cell was picked with the BPF integer
arithmetic. The agent's model inputs then matched `sim_table.py`'s, apart from
EWMAs stored as whole nanoseconds, and predictions differed by at most 0.001
log2.

On Ctrl-C the agent clears the tables, so the scheduler falls back to its
default slice.

## Files

| File | Purpose |
|---|---|
| `common.py` | feature list, cap, kernel constants, `BurstNet`, save/load |
| `features.py` | procwatch captures → per-enqueue dataset |
| `train.py` | training, baselines, evaluation, saving |
| `predict.py` | per-process predicted vs actual remaining bursts |
| `ml_benchmark.py` | PyTorch inference latency (an upper reference, not the in-kernel cost) |
| `visualize.py` | torchviz graph of a trained model |
| `sim_table.py` | offline simulation of the prediction-table deployment (option B) |
| `export_table_spec.py` | writes `models/<run>/table_spec.json`: the cell values of design E for the agent |
| `agent.py` | the userspace BurstNet agent for `burst -p table` (numpy only) |

`comm.json`, `norm.json`, `timeslice.pt`, `timeslice_net_graph` and
`timeslice_net_graph.png` belong to the old two-input model and can be
deleted.
