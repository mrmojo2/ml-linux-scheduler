---
pagetitle: "Guide to figures 1-8"
lang: en
---

# Before the figures: four ideas used everywhere

## 1. What is being predicted

Every time a program (a *task*) is put in the queue to wait for a processor core, an **enqueue**, BurstNet predicts its **remaining burst**: how much more processor time the task will use before it next stops by itself to wait for something (input, disk, a message, a timer). Enqueues come in two kinds:

- a **wakeup**: the task was sleeping and has just become ready; the remaining burst is its whole next stretch of computing;
- a **requeue**: the task was interrupted (preempted) while still computing and goes back into the queue; the remaining burst is what is left of the current stretch.

The *System guide*, chapter 5, has a timeline picture of this.

## 2. Logarithmic scales

Bursts range from about 5 microseconds (µs, millionths of a second) to over 100 milliseconds (ms, thousandths), a factor of more than 20,000. On an ordinary axis everything below 1 ms would be squashed against zero. So most axes are **logarithmic**: each grid step multiplies by 10 (1 µs, 10 µs, 100 µs, 1 ms, …). Equal distances on the axis mean equal *ratios*, not equal differences.

## 3. The error measure: "mean |log₂ error|"

All accuracy figures use the error on a log₂ scale:

| Error | Meaning | Example (true value 1 ms) |
|---|---|---|
| 0 | exactly right | predicted 1 ms |
| 1 | off by a factor of 2 | predicted 2 ms or 0.5 ms |
| 2 | off by a factor of 4 | predicted 4 ms or 0.25 ms |
| 3 | off by a factor of 8 | predicted 8 ms or 0.125 ms |

The "mean |log₂ error|" is the average of these over all predictions. **Lower is better.** It treats "twice too long" and "twice too short" equally, and treats a miss on a 10 µs burst the same as a proportional miss on a 10 ms burst, which is what matters for choosing a time slice.

## 4. Test data and "long" enqueues

- Every accuracy figure is measured on the **test set**: the last 15 % (in time) of each of the 8 recordings, which the model never saw during training. It is "the future" relative to the training data. Where a figure uses a random sample of it, the sample size is printed on the figure.
- **Long enqueues** are those with at least 1 ms of remaining burst (21 % of test enqueues). Their slice matters most: a task that stops after 20 µs never uses up any reasonable slice, so its slice hardly matters.

## The predictors compared in the figures

| Name in figures | Plain description |
|---|---|
| global median | always predicts the same value (the median of all training data); a "knows nothing" reference |
| prev burst | predicts the task's previous burst |
| EWMA 1/2, EWMA 1/8 | a running average of the task's past bursts, giving the newest burst a weight of 1/2 or 1/8; "EWMA 1/8" is the classic textbook estimator for this problem |
| MLFQ-style | "a task that has already run long will keep running": at a wakeup it uses the average of past bursts, at a requeue the time already run in this burst |
| linear | the best straight-line (linear) formula of the same 24 inputs BurstNet uses |
| BurstNet | the project's neural network (24 inputs → 32 → 32 → 1) |

## Where the figures and their numbers come from

`graphs/02_prediction_results/export_data.py` runs the trained model (`ml/neural_net/models/run1`) on the dataset (`ml/neural_net/data/enqueues.csv`, built from the recordings) and writes the plotted numbers to `graphs/02_prediction_results/data/*.csv`. Figure 8's data comes from `ml/neural_net/sim_table.py`. The Octave scripts `graphs/02_prediction_results/fig*.m` draw the figures. Nothing in the figures is invented or hand-adjusted.

### Suggested order in the report

The file numbers follow the order in which the figures were made. For the report, figure files 4 and 5 read better swapped:

| Report order | File | Report section |
|---|---|---|
| 1 | fig1_target_distribution | the dataset: what is predicted |
| 2 | fig2_learning_curve | training: it converged and did not over-fit |
| 3 | fig3_predicted_vs_actual | results: the main accuracy picture |
| 4 | fig5_error_by_model | results: headline comparison |
| 5 | fig4_error_cdf | results: how errors are distributed |
| 6 | fig6_error_by_workload | discussion: where it helps and where it does not |
| 7 | fig7_example_timeline | discussion: one task as an illustration |
| 8 | fig8_table_staleness | deployment design: how much accuracy tables keep |

If there is room for only three, use figures 3, 4 (fig5 file) and 6.

# Figure 1: what is being predicted

![fig1_target_distribution](../02_prediction_results/figures/fig1_target_distribution.png)

## Question it answers

What values does the remaining burst take? How different are wakeups and requeues? This motivates everything else.

## What is plotted

- A **histogram**: the horizontal axis is divided into narrow ranges ("bins") of remaining burst; the height of each step is how many enqueues fell into that range, in thousands.
- Horizontal axis: remaining burst, logarithmic, from 1 µs to 100 ms.
- **Blue**: wakeups. **Orange**: requeues (after a preemption).
- All 4,040,583 enqueues of the dataset (all 8 workloads together).

## How to read it

Find a value on the horizontal axis, for example 10 µs, and read the height: about 350,000 wakeups had a remaining burst in that narrow range. The total area under each curve is the number of enqueues of that kind.

## What it shows

- **Most wakeups are tiny.** The blue peak at 5–10 µs dominates: 72 % of all wakeups have less than 20 µs of work to do. These come mainly from the *pipe* and *messaging* workloads, where tasks pass small messages back and forth, and from the server threads in *mixed*.
- **A narrow blue spike just below 1 ms** comes almost entirely from one workload (*messaging*: 117,000 of 118,000 wakeups in that range), whose tasks do a fixed amount of work per message round.
- **Requeues are spread out and long.** The orange curve is low and flat at short values, rises between 1 and 10 ms (mostly the *schbench* server workers, which do about 10 ms of work per request and get interrupted while doing it), and ends in a **tall spike at 100 ms**.
- **The 100 ms spike is the cap.** CPU-heavy tasks (the *cpu-oversub*, *cpu-saturated* and *matrix* workloads) practically never stop by themselves, so their remaining burst is "longer than anything we can measure". All such values were set to 100 ms, which is far longer than any time slice anyway.

## What it means

- The target spans **more than four orders of magnitude** (×10,000). That is why the model predicts its *logarithm* and why errors are measured as factors.
- There are two very different populations: tiny bursts and very long ones. **No single fixed slice suits both**, which is the motivation for predicting a slice per task.

::: report
*Figure 1: Distribution of the prediction target (remaining CPU burst at each enqueue) over 4.04 million enqueues from eight recorded workloads, separately for wakeups and requeues. The target spans more than four orders of magnitude; values of CPU-bound tasks are capped at 100 ms.*
:::

# Figure 2: training progress (learning curve)

![fig2_learning_curve](../02_prediction_results/figures/fig2_learning_curve.png)

## Question it answers

Did training work, and did the model learn general rules rather than memorising the training data?

## What is plotted

- Horizontal axis: **epoch**, one complete pass of the training algorithm over all training data.
- Vertical axis: mean |log₂ error|.
- **Blue**: error on the **training data**, the data the model learns from.
- **Orange**: error on the **validation data**, a separate 15 % of each recording that the model is never trained on and that is used only to decide when to stop.
- The dot marks the best validation error (epoch 7).

## How to read it

Both lines going down means the model is learning. If the blue line keeps falling while the orange line rises, the model is starting to **memorise** details of the training data that do not carry over to new data (over-fitting).

::: analogy
A student practising exam questions: the blue line is the score on the practice questions, the orange line the score on a mock exam with new questions. At first both improve. Later the student starts memorising the practice answers: the practice score keeps improving but the mock-exam score gets worse. The best moment to stop is when the mock-exam score was best.
:::

## What it shows

- **Rapid learning:** the training error falls from 2.28 to 0.88 within two epochs, and the validation error from 0.90 to 0.83.
- **A long flat phase:** from epoch 3 to 7 both improve slowly; the validation error is lowest at **epoch 7 (0.78)**.
- **The onset of over-fitting:** after epoch 7 the training error keeps falling (to 0.68 at epoch 15) while the validation error creeps up (to about 0.83). Training stopped automatically after 8 epochs without improvement (at epoch 15), and the **weights from epoch 7 were kept**.
- The training line in epoch 1 is high because it is the average over that epoch, during which the model was still very poor; the validation error is measured at the end of the epoch.

## What it means

- Training converged quickly and stably; the model is small enough (1,889 weights) that it does not need long training.
- Until the chosen epoch, training and validation errors are almost identical: the model learned rules that also hold on data it has not seen.
- The final reported accuracy (figures 3–6) is measured on the **test set**, which lies later in time than the validation set. Its error (0.92) is somewhat higher than the validation error (0.78): predicting further into the future is harder. Only the test-set number should be quoted as "the" accuracy.

::: report
*Figure 2: Training and validation error of BurstNet per epoch. Validation error is lowest at epoch 7, after which the model begins to over-fit; early stopping keeps the epoch-7 weights.*
:::

# Figure 3: predicted against actual

![fig3_predicted_vs_actual](../02_prediction_results/figures/fig3_predicted_vs_actual.png)

## Question it answers

For each enqueue, how close is the prediction to what actually happened? This is the main "how good is the model" picture.

## What is plotted

- Each of 200,000 randomly chosen test enqueues is placed at **x = actual remaining burst** and **y = predicted remaining burst** (both logarithmic).
- Because there are too many points to draw individually, the plane is divided into small squares and each square is coloured by **how many enqueues fell into it** (darker = more; the colour bar on the right is itself logarithmic: 1, 10, 100, 1,000, 10,000). White means none.
- The **black diagonal** is a perfect prediction (predicted = actual). The **two thin lines** on either side mark "off by a factor of 2".
- **Left:** the classic textbook average (EWMA 1/8). **Right:** BurstNet. Both panels use the same axes and colours.

## How to read it

- A point **on the diagonal** is a perfect prediction; **between the thin lines**, within 2×.
- A point **above** the diagonal is a prediction that was **too long**; **below**, **too short**.
- A **horizontal band** means "the predictor said the same value whatever actually happened": it is not distinguishing between cases.
- A good predictor concentrates the colour along the diagonal over the whole range.

## What it shows

- **The textbook average (left) forms horizontal bands.** The clearest is at a predicted 5–15 ms, stretching from an actual 10 µs to 10 ms: for all those enqueues it predicted roughly the same value, because it only knows the task's long-run average, not whether this particular burst will be short or long. It is often wrong by a factor of 100 or more.
- **BurstNet (right) follows the diagonal** from 5 µs to 100 ms. The darkest region sits on the diagonal at 5–20 µs (the many tiny bursts), and a second dense region on the diagonal from 1 to 100 ms.
- **BurstNet still makes visible errors:** a cloud above the diagonal at small actual values (some short bursts predicted at 0.1–1 ms) and a vertical stripe at an actual 100 ms (CPU-bound tasks sometimes predicted at only 1–30 ms).
- Summary numbers in the panel titles: mean error 1.73 → **0.92**; within a factor of 2: 54 % → **72 %**.

## What it means

The network has learned to tell apart, *at each enqueue*, whether a task is about to do a little or a lot of work, which an average of past behaviour cannot do. This picture is the closest thing to a "fit" plot for a model with 24 inputs: there is no single input to draw a curve against, so prediction is plotted against reality.

::: report
*Figure 3: Predicted against actual remaining burst for 200,000 test enqueues, for the classic exponential average (left) and BurstNet (right). Colour gives the number of enqueues per cell (log scale); the diagonal is a perfect prediction and the thin lines mark a factor-of-2 error.*
:::

# Figure 4 (file fig5): mean error of every predictor

![fig5_error_by_model](../02_prediction_results/figures/fig5_error_by_model.png)

## Question it answers

Is the neural network better than the simple methods, and by how much? This is the headline comparison.

## What is plotted

- One bar per predictor; bar length = mean |log₂ error| on the test set. **Shorter is better.** BurstNet is blue.
- **Left:** all test enqueues. **Right:** only long enqueues (≥ 1 ms remaining).
- Note that the two panels have **different horizontal scales** (0–4 and 0–10).

## What it shows

| Predictor | All enqueues | Long (≥ 1 ms) |
|---|---|---|
| global median | 3.39 | 9.31 |
| prev burst | 1.79 | 3.92 |
| EWMA 1/2 | 1.59 | 2.48 |
| EWMA 1/8 | 1.73 | 2.31 |
| MLFQ-style | 1.49 | **1.00** |
| linear | 1.40 | 1.85 |
| **BurstNet** | **0.92** | 1.01 |

- **All enqueues: BurstNet is best by a wide margin.** Its error of 0.92 corresponds to a typical miss of a factor of about 1.9; the next best (linear, 1.40) to about 2.6.
- **The linear model uses exactly the same 24 inputs** and reaches only 1.40. The improvement therefore comes from the network's ability to **combine** inputs non-linearly (for example "short sleep *and* woken by the same program *and* history of tiny bursts"), not just from having good inputs.
- **Long enqueues: BurstNet and the MLFQ-style rule are tied** (1.01 against 1.00). Everything else is far worse; the textbook average is off by a factor of about 5 on average.
- The "knows nothing" global median is off by a factor of about 10 overall and 600 on long bursts, which shows how much information the other predictors extract.

## What it means

The network clearly wins overall, but on the long bursts, where the time slice actually matters, a one-line rule ("it has already run long, so it will keep running") is just as good. The reason is that for long-running tasks the time already run is an excellent predictor, and there is little left for a network to add. This tie is important for interpreting the scheduler results later (*System guide*, chapter 12) and should be stated honestly in the report.

::: report
*Figure 4: Mean absolute log₂ error of each predictor on the test set, for all enqueues (left) and for enqueues with at least 1 ms remaining (right). BurstNet is best overall; on long bursts it ties with the MLFQ-style heuristic.*
:::

# Figure 5 (file fig4): how the errors are distributed

![fig4_error_cdf](../02_prediction_results/figures/fig4_error_cdf.png)

## Question it answers

An average can hide a lot. How often is each predictor *nearly* right, and how often *badly* wrong?

## What is plotted

- Horizontal axis: an error factor, from 1× (exactly right) to 32×, logarithmic.
- Vertical axis: the **share of test enqueues whose prediction was within that factor** of the truth.
- One curve per predictor (only the four strongest, for readability). Left: a random sample of 200,000 test enqueues; right: the 42,072 long ones among them.

## How to read it

Pick a factor on the horizontal axis and read each curve's height. For example, at **2×** on the left: BurstNet's curve is at about 72 %, meaning 72 % of its predictions were within a factor of 2. **Higher curves are better.** A curve that rises steeply at the left is often nearly right; a curve that stays low at the right end is sometimes very wrong.

::: analogy
Like a dartboard score: "what share of darts landed within 2 cm of the centre? within 4 cm? within 8 cm?" A better player's curve is higher at every distance.
:::

## What it shows

- **All enqueues (left):** BurstNet's curve is above all others at every factor. Within 2×: BurstNet 72 %, the others 53–57 %. Within 4×: BurstNet about 85 %, the others about 70 %.
- **Long enqueues (right):**
  - The MLFQ-style rule starts at about **34 % at exactly 1×**: for CPU-bound tasks that have already run 100 ms, it predicts the capped value exactly. That is why its average error is so low on long bursts.
  - From about 1.2× to 5× **BurstNet is ahead** (within 2×: 74 % against 64 %).
  - Beyond about 5× the curves cross and the rule is ahead: when BurstNet is wrong on a long burst, it is occasionally **very** wrong (more than 8× off for about 11 % of long enqueues, against about 8 % for the rule).
  - The textbook average (EWMA 1/8) never gets past about 83 %: about 1 in 6 long enqueues are off by more than 32×.

## What it means

BurstNet is more often *close*; the simple rule is less often *disastrously* wrong on long bursts. For a scheduler, a prediction that is far too short on a long burst means the task is interrupted unnecessarily often. This trade-off is one reason better average accuracy does not automatically translate into better scheduling.

::: report
*Figure 5: Share of test enqueues predicted within a given factor of the true remaining burst, for all enqueues (left) and enqueues with at least 1 ms remaining (right). Higher is better.*
:::

# Figure 6: accuracy per workload

![fig6_error_by_workload](../02_prediction_results/figures/fig6_error_by_workload.png)

## Question it answers

Is BurstNet better everywhere, or only for some kinds of programs?

## What is plotted

For each of the 8 recorded workloads, the mean |log₂ error| on that workload's test enqueues, for three predictors: the textbook average (orange), the MLFQ-style rule (green) and BurstNet (blue). **Lower is better.**

## The workloads, in brief

| Workload | What it is |
|---|---|
| cpu-oversub, cpu-saturated | number-crunching programs that want more processor time than exists |
| idle | a quiet desktop |
| matrix | matrix multiplication (heavy computing using lots of memory) |
| messaging | groups of tasks constantly sending each other small messages |
| mixed | a server running next to computing and disk-heavy programs |
| pipe | two tasks passing a token back and forth as fast as possible |
| schbench | a simulated server: requests handed to worker threads |

## What it shows

| Workload | EWMA 1/8 | MLFQ-style | BurstNet |
|---|---|---|---|
| cpu-oversub | 0.23 | **0.21** | 0.27 |
| cpu-saturated | 6.89 | **0.40** | 0.42 |
| idle | 0.91 | 0.91 | **0.84** |
| matrix | 4.82 | 0.89 | **0.88** |
| messaging | 2.16 | 2.14 | **1.34** |
| mixed | 1.50 | 1.67 | **0.87** |
| pipe | 0.37 | 0.37 | **0.18** |
| schbench | 2.12 | 2.26 | **1.34** |

- **CPU-heavy workloads** (cpu-saturated, matrix): the textbook average fails badly (errors of 6.9 and 4.8, i.e. off by factors of about 120 and 28), because it averages bursts that never end. The rule and BurstNet are both good, and the rule is marginally better on the two pure number-crunching workloads.
- **Varied, interactive workloads** (messaging, schbench, mixed): no simple rule works (errors around 1.5–2.3) and **BurstNet is clearly best** (0.87–1.34). On *mixed*, the most realistic workload, its error is about half that of the rules.
- **pipe:** all predictors do well because every burst is nearly identical; BurstNet is still best.

## What it means

A learned predictor pays off where behaviour is **varied**: servers, communication, mixtures of different programs. For a machine that only runs number-crunching jobs, a one-line rule is enough. This is a fair and useful conclusion in itself.

::: report
*Figure 6: Mean absolute log₂ error per recorded workload (test set). BurstNet's advantage is largest on mixed and interactive workloads; on purely CPU-bound workloads it matches the MLFQ-style heuristic.*
:::

# Figure 7: one task, enqueue by enqueue

![fig7_example_timeline](../02_prediction_results/figures/fig7_example_timeline.png)

## Question it answers

What does "following the pattern" look like for a single real task? This figure is an illustration, not evidence.

## What is plotted

- 120 consecutive enqueues of one thread from the test data: a *schbench* server worker in the *mixed* recording (process id 39686).
- Horizontal axis: the enqueue number (1, 2, 3, … in time order). Vertical axis: remaining burst, logarithmic.
- **Black dots:** the actual remaining burst at a wakeup. **White dots:** the actual remaining burst at a requeue.
- **Orange line:** what the textbook average predicted at each enqueue. **Blue line:** what BurstNet predicted. Both predictions were made *before* the outcome was known.

## How to read it

Follow the dots from left to right. A black dot high up (about 10 ms) followed by a staircase of white dots going down means: the task woke up to handle a request needing about 10 ms of computing, was interrupted several times, and each time it had less left to do. A black dot at the bottom (about 10 µs) is a short wakeup where it did almost nothing before sleeping again.

## What it shows

- The worker **alternates between two behaviours**: tiny wakeups of about 10 µs and request bursts of about 10 ms that are split by interruptions into a descending staircase.
- **The textbook average (orange) is a flat line near 5 ms.** It is wrong for both behaviours: about 500× too long for the tiny wakeups and 2× too short at the start of a request.
- **BurstNet (blue) follows the pattern.** It drops to about 10 µs for the tiny wakeups and rises to about 10 ms at the start of a request. During a request it **lowers its prediction as the work is used up**, following the white staircase, because it knows how long the task has already run and how often it has been interrupted.
- **It is not perfect:** several blue spikes go the wrong way, for example predicting about 10 ms at a wakeup that turned out to be 10 µs. Telling which wakeup starts a request is genuinely hard.

## What it means

The figure makes the statistics of figures 3–6 concrete: the network uses the *situation* at each enqueue (the kind of wakeup, the time already run) rather than a single average per task. It should be presented as an illustration chosen to show typical behaviour; the evidence is in figures 3–6.

::: report
*Figure 7: Actual remaining burst (dots) and predictions of the exponential average and BurstNet (lines) for 120 consecutive enqueues of one schbench worker thread in the mixed workload.*
:::

# Figure 8: prediction tables against refresh period

![fig8_table_staleness](../02_prediction_results/figures/fig8_table_staleness.png)

## Question it answers

The network cannot run inside the kernel at every enqueue; instead, a user-space program refreshes a small **table of predictions** per task every T milliseconds, and the kernel looks up one entry (*System guide*, chapter 7). How much accuracy survives this, which table layout is needed, and how often must the tables be refreshed?

## What is plotted

- Horizontal axis: the **refresh period T** in milliseconds (1, 4, 16, 64, 256, 1000), plus "**fresh**": a table recomputed just before every enqueue. "fresh" is not achievable in practice; it isolates the loss caused by the table layout alone. Its connecting line is dotted for that reason.
- Vertical axis: mean |log₂ error| on the test set (lower is better). Left: all enqueues; right: long enqueues.
- **Four blue lines, light to dark: table designs A to D**, from the simplest table to the richest:

| Design | Table indexed by | Cells per task |
|---|---|---|
| A | sleep length (wakeups), time already run (requeues) | 53 |
| B | A + number of interruptions so far (requeues) | 157 |
| C | B + number of tasks on the core (wakeups) | 265 |
| D | C + number of tasks on the core (requeues too) | 785 |

- **Reference lines:** the black line is BurstNet with exact inputs (no table, figure 4); the dashed green line is the MLFQ-style rule.

## How to read it

Each line shows how a table design's error grows as tables are refreshed less often (moving right). The distance between a line and the black reference is the accuracy lost by using tables. A design is good if its line stays close to the black line at a practical refresh period.

## What it shows

- **Design matters a lot.** On long bursts (right), design A is stuck at about 1.45, far worse than both the exact network and the rule (1.00). Without knowing how often the task has already been interrupted, the table cannot tell long-running tasks apart. Designs B–D, which add that information, come down to 1.01–1.10.
- **Design D keeps almost all of the network's accuracy on long bursts**: about 1.01 at T = 4–64 ms, equal to the exact network.
- **Over all enqueues (left), staleness costs more.** Errors rise steadily with T, because the many short, frequent bursts change the task's history between refreshes. At T = 16 ms design D is at 1.12, between the exact network (0.91) and the rule (1.50). At T = 1000 ms (1 second) all designs approach the rule's level.
- **A small oddity:** on long bursts, designs B–D are slightly *better* at T = 4–64 ms than at "fresh". The effect is small (about 0.03) and was not investigated.

## The design actually used (E)

The scheduler implements **design E**: the same indices as D, but with ranges twice as wide, which halves the table to **395 cells (about 1.6 KB per task)**. It is not drawn in the figure; its numbers, from the same simulation, are almost identical to D's:

| | fresh | T = 16 ms | T = 64 ms | T = 1 s |
|---|---|---|---|---|
| design D, all / long | 0.99 / 1.04 | 1.12 / 1.01 | 1.16 / 1.02 | 1.44 / 1.17 |
| **design E, all / long** | 1.00 / 1.06 | **1.13 / 1.03** | 1.17 / 1.04 | 1.46 / 1.20 |

## What it means

A table-based deployment is viable on paper: with the right indices and a refresh every 16–64 ms it keeps most of the network's advantage overall and all of it on long bursts. This figure is the reason the project chose design E with T = 16 ms.

::: warn
This is a simulation on recorded data. It does not include the processor time the agent itself needs, and the data were recorded under Linux's default scheduler. In the real system, the agent's cost turned out to be significant (*System guide*, chapter 11), which this figure cannot show.
:::

::: report
*Figure 8: Offline simulation of the prediction-table deployment. Mean absolute log₂ error against the agent's refresh period for table designs A–D (light to dark), for all enqueues (left) and enqueues with at least 1 ms remaining (right). Reference lines: BurstNet with exact inputs and the MLFQ-style heuristic.*
:::

# What figures 1–8 do and do not show

**They show** that BurstNet predicts the remaining CPU burst much better than classic estimators overall (figures 3–5), especially on varied and interactive workloads (figure 6); that it ties with a simple rule on the long bursts where the slice matters (figures 4–5); that training was sound (figure 2); and that a table-based deployment can keep most of this accuracy on paper (figure 8).

**They do not show** that a scheduler using these predictions runs programs faster. All eight figures measure *prediction accuracy on recorded data*. Whether the predictions improve scheduling was tested afterwards with the real scheduler and benchmarks. It did not improve on fixed slices, for reasons explained in the *System guide*, chapters 11–12. In the report, figures 1–8 belong to the "prediction" part, and the benchmark results need their own figures.
