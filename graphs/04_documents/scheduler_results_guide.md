---
pagetitle: "Guide to figures 9-17"
lang: en
---

# Before the figures

## What was tested

All configurations except the first are **our scheduler** (chapter 8 of the *System guide*). They differ only in how each task's **slice** is chosen. The slice is the processor time a task asks for per turn: it sets the task's deadline, and so both how soon it runs and how long it runs before the next decision. Linux's own EEVDF works the same way, but every task asks for the same 2.8 ms there.

| Name in figures | What it is |
|---|---|
| **Linux EEVDF** | Linux's own scheduler, untouched: the reference. Drawn dark grey, and as a dashed line in many figures. |
| **fixed 3 ms** | our scheduler, every task asks for 3 ms: our scheduler *without* any prediction |
| **'ran long' rule** | slice = the time the task has already run in this burst (or its average burst, at a wakeup), between 0.25 and 12 ms |
| **'ran long' rule (capped)** | the same, but never more than 3 ms: it can only *shorten* slices |
| **BurstNet** | slice = BurstNet's prediction of the remaining burst, read from the prediction tables the agent writes, between 0.25 and 12 ms |
| **BurstNet (capped)** | the same, but never more than 3 ms |
| **agent only (dry run)** | the agent runs and does all its work, but the scheduler ignores it and uses 3 ms: the *cost* of the agent, without its predictions |
| **v1: one shared queue** | the first version of our scheduler (one queue for all 8 CPUs), fixed 3 ms; replaced, kept as evidence |

Colours always mean the same family: **dark grey** Linux, **light grey** our fixed slices, **green** the "ran long" rule, **blue** BurstNet, **pale blue** agent only, **yellow** the first version. Every row is also labelled by name.

## The four benchmarks

Each benchmark ran for 30 seconds, 3 times per configuration, on the same laptop (8 CPUs), with nothing else running.

| Benchmark | What runs | What it represents |
|---|---|---|
| **cpu** | 16 number-crunching workers at 60 % load on 8 CPUs | more work than the machine can do |
| **matrix** | 8 matrix-multiplication workers | heavy computing that uses the memory caches |
| **schbench** | 2 message threads hand requests to 8 worker threads, each request needs a few ms of computing | a busy server |
| **mixed** | a smaller server (1 message thread, 4 workers) next to 4 busy CPU workers and 4 disk workers | a realistic machine doing several things |

## The measurements

- **Work per second** (cpu, matrix): operations completed per second (stress-ng's "bogo-ops"). Higher is better.
- **Requests per second** (schbench, mixed): requests the server completed. Higher is better.
- **Wakeup latency**: time from a worker being woken (a request is waiting for it) until it actually runs. Lower is better.
- **Request latency**: time from a request arriving until it is finished. Lower is better.
- **Percentiles.** Latencies vary from one request to the next, so they are summarised by percentiles. **p50** (the median) is the typical case: half the requests are faster. **p99** is the tail: 1 request in 100 is slower. **p99.9**: 1 in 1,000. Users notice the slow cases, so p99 is the headline number.
- **Context switches**: how often a CPU switched from one task to another. **Migrations**: how often a task moved to a different CPU. Both counted by `perf stat` during the cpu and matrix runs.

::: analogy
Percentiles are like the waiting times at a supermarket checkout. The median is how long a normal customer waits. The p99 is the wait of the unluckiest customer in a hundred, the one who complains. A store can have a short median wait and still have angry customers if its p99 is bad.
:::

## How to read the bar charts

Most figures are horizontal bar charts with one row per configuration. In each row:

- the **bar** is the mean of the 3 runs;
- the **white dots** are the 3 individual runs. If they are close together, the result is stable; if they are far apart, small differences between bars mean little;
- the **number** at the end is the mean;
- a **dashed line**, where drawn, marks Linux's EEVDF.

## Suggested order in the report

| Report order | File | Report section |
|---|---|---|
| 1 | fig09_prediction_vs_scheduling | introduction or conclusion: the result in one picture |
| 2 | fig16_v1_vs_v2 | scheduler design: why one queue per CPU |
| 3 | fig11_throughput | results: no configuration costs throughput |
| 4 | fig10_latency_results | results: the main latency comparison |
| 5 | fig13_latency_percentiles | results: typical case against tail |
| 6 | fig15_context_switches | analysis: the slices really changed |
| 7 | fig12_overhead_vs_prediction | analysis: cost of the agent against effect of the predictions |
| 8 | fig14_capping | analysis: long slices are the problem |
| 9 | fig17_agent_timeline | analysis: what the agent did during the benchmarks |

If there is room for only three, use figures 9, 10 and 12.

# Figure 9: prediction against scheduling

![fig09_prediction_vs_scheduling](../03_scheduler_results/figures/fig09_prediction_vs_scheduling.png)

## Question it answers

The whole project in one picture: did better predictions give better scheduling?

## What is plotted

- **Left ("before")**: the prediction error of the "ran long" rule and of BurstNet on the test data, from the prediction study (figure 4 of the first guide). Mean |log₂ error|: 1 means "typically off by a factor of 2". Lower is better.
- **Right ("after")**: the same two predictors used as slices in our scheduler, plus fixed 3 ms slices, on the schbench server benchmark. The measure is the request p99: the time within which 99 % of requests finish. Lower is better. The dashed line is Linux's EEVDF (33 ms).

## What it shows

- **Before:** BurstNet predicts much better than the rule (0.92 against 1.49).
- **After:** BurstNet's slices give somewhat faster slow requests than the rule's (86 ms against 93 ms), so the better predictor does lead to the better *predicted* policy. But both are clearly worse than not predicting at all (fixed 3 ms: 58 ms).
- Our scheduler with fixed slices is itself slower than Linux (58 ms against 33 ms). That gap has nothing to do with the network (figure 13 and the *System guide*, chapter 11).

## What it means

Better prediction did not automatically mean better scheduling. Figures 12 and 14 show the two reasons: the cost of running the agent, and the fact that turning a prediction directly into a slice length gives long slices to the tasks that compute the most.

::: report
*Figure 9: Left: mean prediction error of the "ran long" heuristic and BurstNet on the test set. Right: the 99th-percentile request latency of schbench when each predictor sets the time slices in our scheduler, compared with fixed 3 ms slices; the dashed line is Linux's EEVDF. Mean of 3 runs; dots are individual runs.*
:::

# Figure 10: latency results for every configuration

![fig10_latency_results](../03_scheduler_results/figures/fig10_latency_results.png)

## Question it answers

How does every configuration do on the two benchmarks where responsiveness matters?

## What is plotted

Four panels, each with one bar per configuration (mean of 3 runs, dots = runs, dashed = Linux):

- **top left**: schbench request p99 (ms), lower is better;
- **top right**: schbench requests per second, higher is better;
- **bottom left**: mixed wakeup p99 (µs), lower is better;
- **bottom right**: mixed requests per second, higher is better.

## What it shows

| | Linux | fixed | rule | rule capped | BurstNet | BurstNet capped | agent only |
|---|---|---|---|---|---|---|---|
| schbench request p99 | 33 ms | 58 ms | 93 ms | **53 ms** | 86 ms | 82 ms | 72 ms |
| schbench requests/s | 619 | 585 | 538 | **605** | 564 | 554 | 587 |
| mixed wakeup p99 | 399 µs | **48 µs** | 50 µs | 63 µs | 1,565 µs | 2,089 µs | 1,929 µs |
| mixed requests/s | 427 | **382** | 359 | 362 | 356 | 339 | 357 |

(bold = best of our scheduler's configurations)

- **Linux is best on three of the four measures.** On the mixed workload's wakeups, all versions of our scheduler without the agent are *faster* than Linux (48–63 µs against 399 µs): they interrupt the running task immediately when a worker wakes up.
- **Among our configurations, the capped rule is best on schbench** and fixed slices are best on the mixed workload.
- **Every configuration with the agent running** (both BurstNet bars and agent only) has mixed wakeup p99 of 1.5–2.1 ms, 30–40 times worse than without the agent. This includes the dry run, whose predictions are not used.
- The run dots are close together almost everywhere, so these differences are real, not noise. The exception is small differences in requests per second (a few percent).

## What it means

No configuration that uses predictions beats fixed slices on the mixed workload, and only the capped rule beats them on schbench. The pale-blue "agent only" bar shows that on the mixed workload, simply *running* the agent causes the damage. Figure 12 takes this apart.

::: report
*Figure 10: Latency-sensitive benchmarks for every configuration: schbench request p99 and throughput (top), mixed-workload wakeup p99 and throughput (bottom). Bars are means of 3 runs, dots individual runs; the dashed line is Linux's EEVDF.*
:::

# Figure 11: throughput of the CPU-heavy benchmarks

![fig11_throughput](../03_scheduler_results/figures/fig11_throughput.png)

## Question it answers

Does any configuration make the computer do less work?

## What is plotted

Work per second on the cpu and matrix benchmarks, as a **percentage of Linux's EEVDF** (100 %, dashed line). Each row shows the 3 runs as coloured dots, the range between them as a line, and the mean as a black tick, with the mean also printed on the right. Note the axis: it only spans 94–106 %, so small differences look large.

## What it shows

- Every configuration is within **2 %** of Linux: 98.0–100.8 %.
- The spread between runs of the same configuration (up to 3 % for the capped rule and for Linux on matrix) is as large as the differences between configurations.

## What it means

Throughput is **at parity**: no slice rule, and not the agent, costs measurable throughput on CPU-heavy work. This is expected: when every CPU is busy with long computations, it hardly matters in which order they run. The differences between configurations are about responsiveness (figures 10 and 13), not about how much gets done.

::: report
*Figure 11: Throughput of the CPU-bound benchmarks relative to Linux's EEVDF. Dots are individual runs, the black tick their mean. All configurations are within about 2 % of EEVDF, comparable to the run-to-run variation.*
:::

# Figure 12: the agent's cost against the effect of its predictions

![fig12_overhead_vs_prediction](../03_scheduler_results/figures/fig12_overhead_vs_prediction.png)

## Question it answers

BurstNet slices did worse than fixed slices. Is that because the *predictions* are bad, or because *running the agent* costs too much?

## The idea of the experiment

Three configurations of our scheduler, each differing from the previous by exactly one thing:

| Configuration | Agent running? | Predictions used? |
|---|---|---|
| fixed 3 ms | no | no |
| agent only (dry run) | yes | no: the scheduler uses 3 ms for everyone |
| BurstNet | yes | yes |

- **fixed → agent only** = the cost of running the agent;
- **agent only → BurstNet** = the effect of the predictions themselves.

::: analogy
To find out whether a new delivery route is slower because of the route or because the new van is heavier, drive the new van on the *old* route first. That is the dry run: the new "van" (the agent) on the old "route" (3 ms slices).
:::

## What it shows

| | fixed | agent only | BurstNet | agent's cost | effect of predictions |
|---|---|---|---|---|---|
| mixed: wakeup p99 | 48 µs | 1,929 µs | 1,565 µs | +1,881 µs | −364 µs |
| mixed: requests/s | 382 | 357 | 356 | −25 | −1 |
| schbench: request p99 | 58 ms | 72 ms | 86 ms | +14 ms | +14 ms |
| schbench: requests/s | 585 | 587 | 564 | +2 | −23 |

- **Mixed workload: the whole slowdown is the agent's cost.** Agent only and BurstNet are equal (the run dots overlap). Using the predictions neither helped nor hurt.
- **schbench: about half each.** Running the agent raises the slow requests from 58 to 72 ms; using its predictions raises them further to 86 ms and costs about 4 % of throughput.

::: warn
Fixed 3 ms was measured in an earlier sitting (about 14:26) than agent only (18:40) and BurstNet (17:35). On the mixed workload the gap is far too large to be a session effect, and the capped rule, measured in the later sitting without the agent, confirms it (wakeup p99 63 µs). The schbench split (58 → 72 → 86 ms) is less certain; re-running fixed and agent only back to back would settle it.
:::

## What it means

The deployment design (a separate program refreshing tables 60 times per second) is too expensive for latency-sensitive work: on the mixed workload the agent uses about 27 % of one CPU (figure 17), on the same CPUs as the server. This is the strongest argument for moving the prediction into the kernel (*System guide*, chapter 12). Separately, on schbench, the predictions themselves made things worse, which figure 14 explains.

::: report
*Figure 12: Decomposition of the BurstNet configuration's latency penalty. "Agent only" runs the BurstNet agent but ignores its predictions, isolating the agent's overhead (fixed → agent only) from the effect of the predicted slices (agent only → BurstNet).*
:::

# Figure 13: typical case against slow cases

![fig13_latency_percentiles](../03_scheduler_results/figures/fig13_latency_percentiles.png)

## Question it answers

Are the differences between schedulers in the typical case, or only in the slow cases?

## What is plotted

Four panels: wakeup and request latency, for schbench (top) and mixed (bottom). Along the horizontal axis are four percentiles, from the typical case (p50) to the slowest 1 in 1,000 (p99.9). The vertical axis is **logarithmic**: each grid line is ten times the one below. Four configurations: Linux, fixed 3 ms (dashed), the capped rule and BurstNet. Mean of 3 runs.

## How to read it

A line that rises steeply to the right means "usually fine, occasionally very slow". Two lines that start together and separate to the right differ only in the slow cases.

## What it shows

- **Typical case (p50): our scheduler is as good as Linux or better.** A typical schbench worker wakes in 10–11 µs with our scheduler against 52 µs with Linux, and typical requests take the same time (about 24 ms) everywhere.
- **The differences are in the tail.** Request p99.9 on schbench: Linux 45 ms, fixed 99 ms, BurstNet 140 ms. On the mixed workload Linux stays flatter than all our configurations at p90 and beyond.
- **BurstNet has the steepest tail** in three of the four panels.
- **One anomaly:** with the capped rule the *typical* schbench wakeup takes 1.9 ms instead of about 10 µs (the green line starts high on the top left), although its tail is like the others. This has not been investigated.

## What it means

Our scheduler is quick to respond in the common case, because it interrupts running tasks eagerly, but it lets a few requests wait much longer than Linux does. Linux has protections that our simpler scheduler lacks: an eligibility check, and rules that let a running task finish some work before it can be interrupted. This is a property of our base scheduler, already present with fixed slices, and the predicted slices make the tail longer still.

::: report
*Figure 13: Wakeup and request latency percentiles (log scale) for Linux's EEVDF, our scheduler with fixed slices, the capped "ran long" heuristic and BurstNet; mean of 3 runs. Differences are small at the median and grow in the tail.*
:::

# Figure 14: what capping the slice changes

![fig14_capping](../03_scheduler_results/figures/fig14_capping.png)

## Question it answers

Do the predicted slices hurt because some of them are *long*?

## What is plotted

For the "ran long" rule (green) and BurstNet (blue), each panel joins two results: the **hollow dot** is the uncapped version (slices up to 12 ms), the **filled dot** the capped version (never more than 3 ms). The dashed line is fixed 3 ms slices. Each dot is a mean of 3 runs.

## What it shows

| | rule: uncapped → capped | BurstNet: uncapped → capped | fixed |
|---|---|---|---|
| schbench request p99 | 93 → **53 ms** | 86 → 82 ms | 58 ms |
| schbench wakeup p99 | 11.1 → **5.4 ms** | 9.7 → **5.3 ms** | 5.3 ms |
| schbench requests/s | 538 → **605** | 564 → 554 | 585 |
| mixed wakeup p99 | 50 → 63 µs | 1,565 → 2,089 µs | 48 µs |

- **For the rule, capping turns the worst configuration into the best one** of our scheduler on schbench, better than fixed slices on requests (53 against 58 ms) and throughput.
- **For BurstNet, capping fixes the slow wakeups** (back to the fixed-slice level), but not the slow requests or the throughput.
- On the mixed workload capping makes little difference; the agent's cost dominates there (figure 12).

## What it means

Long slices are part of the problem: a task given 12 ms keeps its CPU while woken workers wait. With the cap, a prediction can only *shorten* a slice. Tasks predicted to finish soon then get an earlier deadline and go first, while no task holds a CPU longer than before. That worked well for the rule. For BurstNet it was not enough: on schbench the agent's cost remains (figure 12), and the agent itself is a task that has to wait for a CPU (figure 17). The capped rule's result points to the most promising policy: **use predictions to decide who goes first, not to give anyone longer**.

::: report
*Figure 14: Effect of capping the predicted slice at 3 ms (hollow: uncapped, up to 12 ms; filled: capped) for the "ran long" heuristic and BurstNet; dashed: fixed 3 ms slices. Capping makes the heuristic the best configuration on schbench, but helps BurstNet only on wakeup latency.*
:::

# Figure 15: did the slices really change?

![fig15_context_switches](../03_scheduler_results/figures/fig15_context_switches.png)

## Question it answers

Before blaming or crediting the predictions, check that they actually changed what the scheduler did. If slices became longer, CPUs should switch between tasks less often.

## What is plotted

The number of context switches in each 30-second run of the cpu and matrix benchmarks (thousands), measured by `perf stat`. Bars = mean, dots = runs, dashed = Linux.

## What it shows

- **cpu benchmark: the predicted slices are clearly longer.** BurstNet: 29 thousand switches, against 69 thousand for BurstNet capped at 3 ms (measured minutes later, same agent, same predictions, only no slice above 3 ms) and 67 thousand for agent only. The CPU-bound workers were predicted to keep running, so they got long slices and were switched less often. The uncapped rule (49 k) shows the same effect, less strongly.
- **matrix benchmark:** Linux switches far less than any of our configurations (6 k against 9–36 k), and the uncapped rule switches *more* than fixed slices, with large run-to-run spread.
- **An unexplained difference:** fixed 3 ms (91 k) and agent only (67 k) should behave alike on the cpu benchmark, since both use 3 ms slices. They were measured in different sessions: the benchmarks ran in three sittings (Linux, v1, fixed and the uncapped rule around 13:15–14:40; BurstNet, BurstNet capped and the capped rule around 17:35–17:50; agent only around 18:40). The safest comparisons are within one sitting, such as BurstNet against BurstNet capped.

## What it means

The mechanism works as designed: BurstNet's predictions really did make the scheduler give CPU-bound tasks longer slices, about 2.4 times fewer switches than the same predictions capped at 3 ms. This rules out "the predictions were not used" as the explanation for the results; they were used, and figures 12 and 14 show their effect.

::: report
*Figure 15: Context switches per 30 s run on the CPU-bound benchmarks. Longer slices mean fewer switches; BurstNet's predicted slices reduce switches on the cpu benchmark by about 2.4× compared with the same predictions capped at 3 ms.*
:::

# Figure 16: why one queue per CPU

![fig16_v1_vs_v2](../03_scheduler_results/figures/fig16_v1_vs_v2.png)

## Question it answers

The first version of our scheduler used one queue shared by all 8 CPUs. Why was it replaced?

## What is plotted

Three measures for Linux, the first version (**v1**, one shared queue) and the second version (**v2**, one queue per CPU, used for every other result), all with fixed 3 ms slices. Left: migrations (tasks moved to another CPU) per 30-second cpu run. Middle: schbench request p99. Right: schbench typical (p50) wakeup. Lower is better everywhere.

## What it shows

| | Linux | v1: shared queue | v2: queue per CPU |
|---|---|---|---|
| migrations per run | 102 | 35,714 | 28 |
| schbench request p99 | 33 ms | 124 ms | 58 ms |
| schbench wakeup p50 | 52 µs | 1,705 µs | 11 µs |

- v1 moved tasks between CPUs **about 350 times more often** than Linux. Each move loses the data the old CPU had in its caches.
- v1's slow requests were twice as slow as v2's, and its typical wakeup 150 times slower.

## What it means

With one shared queue, a CPU that became free took whichever waiting task had the earliest deadline, from anywhere. Tasks therefore kept changing CPUs, and a task that interrupted a CPU to run was often not the one that then ran there. One queue per CPU, like Linux, fixed both. This is a design decision backed by measurements, worth a short section in the report.

::: report
*Figure 16: First version of our scheduler (one run queue shared by all CPUs) against the second (one queue per CPU) and Linux's EEVDF, all with fixed slices: task migrations per 30 s cpu run, schbench request p99 and median wakeup latency.*
:::

# Figure 17: the agent during the benchmarks

![fig17_agent_timeline](../03_scheduler_results/figures/fig17_agent_timeline.png)

## Question it answers

What did the BurstNet agent do while the benchmarks ran, and did it keep up?

## What is plotted

The whole BurstNet session (about 6 minutes: cpu, matrix, schbench and mixed, 3 runs each, shaded bands), one point per 5-second stats line of the agent's log.

- **Top**: how long one refresh took (reading the task states, running the network for changed tasks, writing their tables): average (dark blue) and slowest (light blue) in each 5 seconds, on a log scale. The dashed line is the 16 ms refresh period: a refresh slower than that is late.
- **Middle**: the agent's processor use, as a percentage of one CPU (the machine has 8), for the BurstNet session (dark) and the dry-run session (light).
- **Bottom**: prediction tables written per second.

The log has no clock times, so the bands are placed from the end of the log backwards; they are accurate to about ±5 s.

## What it shows

| Benchmark | tables written/s | agent CPU | average refresh | slowest refresh | late refreshes per 5 s |
|---|---|---|---|---|---|
| cpu | 251 | 11 % | 9.1 ms | 62 ms | 9 |
| matrix | 281 | 10.5 % | 7.8 ms | 332 ms | 42 |
| schbench | 865 | 19 % | 5.8 ms | 161 ms | 9 |
| mixed | 1,156 | 27 % | 5.1 ms | 63 ms | 3 |

(of about 300 refreshes per 5 s)

- **The agent's work follows the workload.** Server workloads have many tasks whose history changes constantly, so many more tables must be recomputed: about 1,150 per second on the mixed workload, using 27 % of one CPU. The CPU benchmarks need about 250 per second and 10–11 %.
- **The agent's CPU use is the same whether or not its predictions are used** (dark and light lines overlap). This is why the dry run reproduces the cost.
- **The agent fell behind during the matrix benchmark:** refreshes took up to a third of a second, and many were late. In the dry run, with the same workload, refreshes averaged 1.8 ms instead of 7.8 ms. The agent is itself a task scheduled by our scheduler. When BurstNet gave the matrix workers long slices, the agent had to wait for a CPU too.

## What it means

The table-based design keeps the kernel's work small, but moves a significant amount of work into a separate program that competes with the workload for CPU. It also depends on getting CPU in time, which the long slices made harder. This is the practical cost the offline simulation (figure 8) could not show, and the main reason to move the prediction into the kernel in future work.

::: report
*Figure 17: BurstNet agent activity during the benchmark session: refresh duration against the 16 ms period (top, log scale), agent CPU use for the BurstNet and dry-run sessions (middle), and prediction tables written per second (bottom). Shaded bands mark the four benchmarks.*
:::

# What figures 9–17 do and do not show

**They show**:

- our scheduler with fixed slices matches Linux on throughput and on typical latency, but has longer latency tails (figures 10, 11, 13);
- one queue per CPU was necessary (figure 16);
- BurstNet's predictions did change the slices as designed (figure 15);
- using them did not beat fixed slices, because of the agent's own cost (figures 12, 17) and because long predicted slices delay other tasks (figure 14);
- the capped rule, which can only shorten slices, was the best configuration on the server benchmark (figures 10, 14).

**They do not show** how BurstNet would perform without the agent's cost (inside the kernel), with a "shorten only" policy on Linux's real EEVDF, or on other machines and real applications. Each figure rests on 3 runs of 30 seconds on one laptop. Differences of a few percent, especially in throughput and requests per second, are within the run-to-run variation; the conclusions above rest on the large differences only.
