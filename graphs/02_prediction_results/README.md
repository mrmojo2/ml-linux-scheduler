# 02_prediction_results: figures 1–8 (before the scheduler)

These Octave scripts draw the figures that evaluate the burst-length predictor
(BurstNet) against simple baselines. Every number comes from the real procwatch
captures, by way of `ml/neural_net/data/enqueues.csv`, and from the trained
model in `ml/neural_net/models/run1`. Nothing is simulated.

## Is this "curve fitting"?

Not really. Curve fitting means choosing a formula, for example y = a·x + b,
and drawing it through the data points. BurstNet is a **regression model**:
it maps 24 input features to one number, the predicted remaining CPU burst.
There is no single x variable you could draw a fitted curve against.

A regression model is shown by measuring **how accurate its predictions are
on data it never saw during training** (the test set, the last 15% of each
capture in time order). Figure 3 is the closest thing to a "fit" plot:
predicted value against actual value, where a perfect model puts every point
on the diagonal.

## How to regenerate

```sh
# 1. export plot data from the dataset and the trained model (from the repository root)
ml/.venv/bin/python graphs/02_prediction_results/export_data.py      # writes data/*.csv here
(cd ml/neural_net && ../.venv/bin/python sim_table.py data/enqueues.csv --model models/run1)   # figure 8 data

# 2. draw the figures (Octave, from this directory)
cd graphs/02_prediction_results && octave --no-gui make_all.m        # writes figures/*.pdf and *.png
```

Each figure is written as a vector **PDF** (best for LaTeX:
`\includegraphics[width=\linewidth]{fig3_predicted_vs_actual.pdf}`)
and as a 300 dpi **PNG** (for Word or slides). You can run a single figure
with `octave --no-gui --eval "addpath('../shared'); graphics_toolkit qt; fig3_predicted_vs_actual"`.

Note: use `octave --no-gui`, not `octave-cli`. The command-line build has no
working renderer for printing.

## Units used in every figure

* **Remaining burst**: how much more CPU time the task uses before it next
  blocks (sleeps or waits for I/O), measured from the moment it is enqueued.
  This is the model's target. It is capped at 100 ms.
* **Error** = |log2(predicted) − log2(actual)|. An error of 1 means the
  prediction was off by a factor of 2, an error of 2 means off by a factor of 4,
  and so on. Log scale is used because bursts range from about 5 µs to over
  100 ms. Being off by 10 µs matters for a 10 µs burst but not for a 50 ms one.
* **Long enqueues** are those with ≥ 1 ms remaining. For short bursts any
  reasonable slice works, so this is where the choice of slice actually matters.

## Suggested order in the report

| # | File | Report section |
|---|------|----------------|
| 1 | `fig1_target_distribution` | Dataset: what is being predicted |
| 2 | `fig2_learning_curve` | Training: it converged and did not overfit |
| 3 | `fig3_predicted_vs_actual` | Results: the main "fit" picture |
| 4 | `fig5_error_by_model` | Results: headline comparison table, as a chart |
| 5 | `fig4_error_cdf` | Results: the accuracy distribution |
| 6 | `fig6_error_by_workload` | Discussion: where it helps and where it doesn't |
| 7 | `fig7_example_timeline` | Discussion: intuition on a single thread |
| 8 | `fig8_table_staleness` | Design: how much accuracy the userspace-agent tables keep |

If you only have room for three figures, use 3, 5 and 6.

---

## Figure 1: target distribution

**What it shows:** a histogram of the target (remaining burst) over all
4,040,583 enqueues in the dataset, split by enqueue type. A *wakeup* is a task
that was sleeping and became runnable. A *requeue* is a task that was preempted
while still wanting to run.

**How to read it:** the x-axis is log-scaled, so each grid line is 10× the
previous one.

**What to say:**
* The target spans more than four orders of magnitude, which is why the model
  predicts log2 of the burst.
* Most wakeups are very short (5–20 µs): typical I/O and IPC tasks wake up,
  do a little work and sleep again.
* Requeues are longer. The spike at 100 ms is CPU-bound tasks that never block,
  whose target is capped.
* No single fixed time slice suits both groups. This is the motivation for
  predicting a slice per task.

## Figure 2: learning curve

**What it shows:** the mean error on the training data (blue) and on the
validation data (orange) after each training epoch.

**What to say:**
* Error drops sharply in the first two epochs, then levels off.
* Validation error is lowest at epoch 7 and then starts to creep up, while
  training error keeps falling. That is the onset of overfitting.
* Early stopping (patience of 8 epochs) halts training and keeps the epoch-7
  weights.
* Because the train and validation curves stay close until the best epoch, the
  model has generalised rather than memorised the training data.

## Figure 3: predicted vs actual (the "fit" plot)

**What it shows:** a 2-D histogram over a random sample of 200,000 test
enqueues.
* Each enqueue is placed by its actual remaining burst (x) and its predicted
  remaining burst (y).
* Colour is the number of enqueues in each cell, on a log scale. White means
  no enqueues.
* The black diagonal is a perfect prediction. The two thin lines on either side
  mark a factor-2 error.
* The left panel is the classic EWMA 1/8 burst estimator (the textbook
  exponential average, as used in SJF approximations). The right panel is
  BurstNet.
* Both panels share the same axes and colour scale.

**What to say:**
* EWMA forms horizontal bands: it predicts roughly the same value no matter
  what the actual burst turns out to be. In particular, it predicts 5–15 ms
  for many enqueues whose actual burst is 10 µs to 1 ms.
* BurstNet's mass lies along the diagonal over the whole range, from 5 µs to
  100 ms.
* Mean error falls from 1.73 to 0.92. The share of predictions within a
  factor of 2 rises from 54% to 72%.
* This figure is a regression fit, not a curve fit; a better model hugs the
  diagonal more tightly.

## Figure 4: headline comparison (`fig5_error_by_model`)

**What it shows:** the mean error of every predictor on the test set. The left
panel covers all enqueues; the right panel covers long enqueues only. These are
exactly the numbers that `train.py` reported.

The predictors compared:

| Predictor | How it predicts |
|-----------|-----------------|
| global median | always the same value; a "knows nothing" floor |
| prev burst | the task's last complete burst |
| EWMA 1/2, EWMA 1/8 | exponential average of past bursts |
| MLFQ-style | "the longer it has already run, the longer it will keep running" (multi-level feedback queue intuition) |
| linear | linear regression on the same 24 features as BurstNet |
| BurstNet | the 24→32→32→1 neural network |

**What to say:**
* Over all enqueues, BurstNet is best by a wide margin: 0.92 against 1.40 for
  the next best, the linear model on the same features. The gain comes from
  the non-linearity, not from the features alone.
* For long bursts, BurstNet (1.01) and the MLFQ heuristic (1.00) are tied.
  Both are far better than EWMA (2.31). State this honestly in the report.

## Figure 5: error distribution (`fig4_error_cdf`)

**What it shows:** for each factor on the x-axis, the share of test enqueues
whose prediction was within that factor of the truth. Higher and further left
is better. For readability, only the four strongest predictors are drawn.

**What to say:**
* Over all enqueues, BurstNet's curve lies above every baseline everywhere.
  It is within 2× for 72% of enqueues and within 4× for about 85%.
* For long enqueues, BurstNet leads up to about 4×. Beyond that, MLFQ-style
  catches up: MLFQ is rarely badly wrong on CPU hogs, because it simply
  predicts "long".
* The figure also shows the "too short" risk discussed in the report. If the
  predicted slice is far too short, the task gets preempted unnecessarily.

## Figure 6: error per workload

**What it shows:** mean error per captured workload, on that workload's test
enqueues, for EWMA 1/8, MLFQ-style and BurstNet.

**What to say:**
* **cpu-saturated** and **matrix** (CPU-bound): EWMA fails badly, with errors
  of 6.9 and 4.8, because it averages over bursts that never end. MLFQ and
  BurstNet are both good there. MLFQ is marginally better on the pure CPU
  hogs: 0.40 vs 0.42 on cpu-saturated, and 0.21 vs 0.27 on cpu-oversub.
* **messaging**, **schbench** and **mixed** (latency-sensitive or mixed
  behaviour): no single hand-written rule works here, and BurstNet clearly
  wins.
  * messaging: 1.34 vs about 2.1.
  * schbench: 1.34 vs 2.1–2.3.
  * mixed: 0.87 vs 1.5–1.7.
* **pipe**: all three predictors do well, and BurstNet does best.
* Conclusion: the learned model is worth having when workloads are mixed. For
  a machine running only CPU hogs, a simple heuristic is enough.

## Figure 7: example timeline

**What it shows:** 120 consecutive enqueues of one real thread from the test
set, a schbench worker in the `mixed` capture.
* Filled dots are the actual remaining burst at wakeups; hollow dots are the
  actual remaining burst at requeues.
* The lines are what each predictor said at that enqueue, *before* the outcome
  was known.

**What to say:**
* The thread alternates between ~10 µs wakeups and ~10 ms work bursts.
* EWMA (orange) sits at the average, about 5 ms, and is wrong for both kinds.
* BurstNet (blue) follows the pattern. It predicts the short wakeups as short.
  After a requeue, it lowers its estimate as the burst is used up, which comes
  from the elapsed-time and requeue-count features.
* Some of BurstNet's guesses still miss, at the spikes that go the wrong way.
  This is an illustration, not proof; figures 3–6 carry the evidence.

## Figure 8: prediction tables vs refresh period (option B)

**What it shows:** an offline simulation of the planned deployment (see
`ml/neural_net/README.md`, "Deployment design").
* A userspace agent runs BurstNet every T ms and writes a prediction table per
  task. BPF looks up one entry per enqueue.
* The x-axis is the refresh period T. "fresh" means a snapshot taken just
  before every enqueue, so only the table approximation applies and there is
  no staleness.
* The lines are table designs, from A (indexed by sleep and elapsed time only)
  to D (also by requeue count and runqueue length).
* The reference lines are BurstNet with exact features and the MLFQ-style
  heuristic.

Produced by `ml/neural_net/sim_table.py`, which writes `data/optionb_sim.csv`.

**What to say:**
* With only sleep and elapsed time as indices (A), the table throws away what
  matters for long bursts. On those it is no better than the MLFQ heuristic,
  and on all enqueues it degrades quickly with T.
* Indexing by requeue count and runqueue length, which BPF knows exactly at
  the enqueue, recovers almost all of the exact model's accuracy on long
  bursts (1.01 vs 1.00).
* Over all enqueues, accuracy decays slowly with T, because history goes
  stale for tasks with many short bursts. At T = 16 ms the MAE is 1.12,
  between exact BurstNet (0.91) and MLFQ (1.50).
* Conclusion: the userspace-agent design is viable with a refresh period of
  16–64 ms.

---

## Limitations to mention next to the figures

* This is **offline prediction accuracy**. Nothing here shows that a scheduler
  using these predictions improves latency or throughput. That needs the
  sched_ext scheduler and the benchmark suite.
* Train, validation and test splits are taken by time within each capture, so
  test data is always *later* than the training data. However, all workloads
  appear in training. A stricter test is to hold out a whole workload, for
  example `train.py --holdout-label mixed`.
* All captures come from one machine.

## Files

| File | Purpose |
|------|---------|
| `export_data.py` | runs the model on the test split and writes `data/*.csv` |
| `../../ml/neural_net/sim_table.py` | writes `data/optionb_sim.csv` for figure 8 |
| `make_all.m` | draws every figure |
| `fig*.m` | one script per figure; the header comment explains the figure |
| `../shared/pw_*.m` | colours, fonts, figure setup, axes styling, PDF/PNG export and CSV reading, shared with figures 9–17 |

The explanation of every figure for non-specialists is `../04_documents/prediction_figures_guide.pdf`.
