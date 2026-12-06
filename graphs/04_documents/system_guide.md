---
pagetitle: "Learned time slices for Linux: system guide"
lang: en
---


# How to read this guide

The project has three phases, and so does this guide:

1. **Learn** (chapters 3–7): record what the Linux scheduler does, turn the recording into training data, train a small neural network (**BurstNet**) to predict how long a program will keep using the processor, and design a way to use it.
2. **Schedule** (chapters 8–9): build a real scheduler that uses those predictions to decide how long each program may run.
3. **Evaluate** (chapters 10–12): measure the new scheduler against Linux's own and explain the results.

Chapter 1 states the problem and gives the answer up front. Chapter 2 introduces the operating-system ideas that everything else relies on. Chapter 13 lists the limitations, chapter 14 is a glossary, and the appendices list the commands and files.

### Names used in this guide

The code and earlier notes use short internal names. This guide uses plain names instead. When you see an internal name in a results folder or a script, translate it with this table.

| Plain name used here | Internal name | What it is |
|---|---|---|
| Linux's default scheduler (EEVDF) | `eevdf` | the scheduler built into Linux; the reference everything is compared with |
| our scheduler, fixed slices | `burst_fixed` | our scheduler; every program gets the same 3 ms slice |
| our scheduler, first version | `v1_global_queue_burst_*` | an early version with one shared queue (replaced; kept as evidence) |
| "ran long, runs long" rule | `burst_mlfq` | slice = how long the program has already run (a classic textbook idea, *MLFQ*) |
| "ran long" rule, capped at 3 ms | `burst_mlfq_cap3` | the same rule, but never more than 3 ms |
| BurstNet slices | `burst_table` | slice = BurstNet's prediction, read from prediction tables |
| BurstNet slices, capped at 3 ms | `burst_table_cap3` | the same, but never more than 3 ms |
| agent overhead only ("dry run") | `burst_table_dry` | the BurstNet program runs, but its predictions are not used |

Boxes mark four kinds of side notes: **everyday analogies** (green), **key points** (blue), **definitions** (grey), **cautions** (orange), and suggestions **for the report** (purple).

# The problem and the answer in one chapter

## What a CPU scheduler does

A computer runs hundreds of programs at once, but it has only a few processor cores (the machine used here has 8). Most programs are not actually computing most of the time: they are waiting for a key press, a network packet, a disk, or a timer. The **scheduler** is the part of the operating system that decides, many thousands of times per second, *which* waiting program runs on *which* core, and *for how long*.

::: analogy
Think of a supermarket with 8 cashiers (the cores) and a stream of customers (the programs). Most customers buy one item and are done in seconds. A few arrive with a full trolley. The store manager (the scheduler) decides which customer each free cashier serves next, and how long a cashier serves one customer before saying "please step aside, let the next person through, you can continue afterwards". That limit is the **time slice**.
:::

## Why the length of the time slice matters

- **Slice too short:** the cashier keeps switching customers. Every switch costs time (putting one order away, picking up the next), and the cashier's memory of the current order is lost. For a computer this is the cost of a *context switch* and of a "cold" processor cache.
- **Slice too long:** a customer with one item waits behind a full trolley. For a computer this means an interactive program (a web server answering a request, a video call, a mouse click) responds late.

Linux's default scheduler (called **EEVDF**, explained properly in chapter 2) does not hand out slices in turn. It orders tasks by *deadlines*, and each task's deadline is computed from its accumulated (virtual) runtime plus the amount of processor time it **requests**. A task with a smaller request gets an earlier deadline, so it is picked sooner, and it gives the core up sooner. The request therefore works as the task's time slice.

What EEVDF does **not** do is choose the request: a task keeps the default unless the program itself asks for a different one, and almost no program does. On the machine used here, every task we checked had the same request, **2.8 ms** (`se.slice` in `/proc/<pid>/sched`: 39 of 39 tasks). So the one-item customer and the full-trolley customer both "ask for" 2.8 ms, and EEVDF's ordering cannot tell them apart.

## The idea of this project

If the scheduler knew, every time a program asks for the processor, **how much longer that program will keep computing before it stops by itself** (to wait for something), it could choose a slice that fits: short for the quick ones, longer for the heavy ones. That quantity is called the **remaining CPU burst** (chapter 4 defines it exactly). It cannot be known in advance, but it can be **predicted** from the program's past behaviour.

The project therefore asks two questions:

1. **Prediction:** can a small neural network, trained on recorded scheduling behaviour, predict the remaining burst better than the classic hand-written rules?
2. **Scheduling:** if a real scheduler uses those predictions to choose time slices, does the computer actually run better?

## The answer

::: key
1. **Prediction: yes.** On data it never saw during training, BurstNet's typical error is a factor of 1.9 (mean log₂ error 0.92), against a factor of 2.6 or worse for the best hand-written rule (1.40). It is within a factor of 2 of the truth 72 % of the time, against 54 % for the classic textbook predictor. On the long bursts that matter most it is as good as the best rule, not better.
2. **Scheduling: no improvement, for reasons we can name and measure.** In a working scheduler built for this project, BurstNet's predictions did **not** make scheduling better than simply giving every program 3 ms. Two causes were measured:
   - the **cost of running the network** next to the workload (it lives in a separate program that must keep its tables up to date), which on one benchmark accounts for the whole slowdown;
   - **turning a prediction directly into a slice length** gives long slices to programs predicted to run long, and everyone else then waits for them. A hand-written rule has the same problem, and capping the slice helps it more than it helps BurstNet.
3. Our scheduler itself, with plain 3 ms slices, matches Linux's default scheduler on throughput and is faster at reacting to wakeups, but has worse worst-case request times (about 1.7×), mainly because it is much simpler than Linux's.
:::

"Better prediction did not automatically become better scheduling" is a genuine, explainable result. Chapter 12 explains why, and what would come next.

# Operating-system background, in plain words

This chapter introduces only the ideas that later chapters use.

## Programs, threads and tasks

A running program consists of one or more **threads**: independent sequences of instructions, each of which can run on a core. Linux schedules threads; in Linux terminology each one is a **task**. This guide uses "task" and "program" loosely as the same thing.

## The three states of a task

At any moment a task is in one of three states:

| State | Meaning | Supermarket picture |
|---|---|---|
| **running** | it is executing on a core right now | being served by a cashier |
| **ready** (runnable) | it wants a core but all are busy; it waits in a **queue** | standing in line |
| **sleeping** (blocked) | it does not want a core: it is waiting for something else (input, disk, network, a timer, another task) | browsing the shelves; not in line |

The transitions between these states are the events the scheduler reacts to:

- **wakeup:** a sleeping task becomes ready (the data it waited for has arrived). It joins a queue.
- **switch:** a core stops running one task and starts another (a *context switch*).
- **block:** a running task goes to sleep by itself because it has to wait for something.
- **preemption:** a running task is taken off the core although it still wants to run, because its slice ran out or because a more urgent task woke up. It goes back into the queue. In this guide that is a **requeue**.

Every time a task is put into a queue, whether after a wakeup or after a preemption, is an **enqueue**. The enqueue is the moment the scheduler must choose the task's next slice, so it is the moment our predictions are made.

## CPU-bound and interactive tasks

- **CPU-bound** tasks (video encoding, compiling, scientific computing) want to compute continuously. They rarely sleep, so they are usually preempted rather than blocking. What matters for them is **throughput**: how much work gets done per second.
- **Interactive or latency-sensitive** tasks (servers, user interfaces, audio) wake up, do a little work (often 5–20 microseconds), and sleep again. What matters for them is **latency**: how quickly they get a core after waking up.

A good scheduler serves both at once. That is the tension the time slice controls.

## User space and the kernel

The **kernel** is the core of the operating system; the scheduler is part of it. It runs with full privileges and must react within microseconds. Ordinary programs run in **user space**, with limited privileges. Moving information between the two takes time (on the order of microseconds to tens of microseconds), which becomes important in chapter 7.

## eBPF and sched_ext

**eBPF** lets you load small programs into a running Linux kernel without rebuilding or rebooting it. Before loading, the kernel's **verifier** checks the program mathematically: it must not crash, loop forever, or read memory it should not. eBPF programs share data with ordinary programs through **BPF maps**: tables in kernel memory that both sides can read and write.

**sched_ext** (Linux 6.12 and later) extends this to whole schedulers: a scheduler can be written as an eBPF program and switched on and off while the machine runs. If it misbehaves (for example, a task waits too long), the kernel removes it automatically and returns to the default scheduler. This made the project possible: our scheduler could be tested on a normal laptop with no risk of breaking it.

## Linux's default scheduler: EEVDF

Since version 6.6, Linux uses **EEVDF** ("Earliest Eligible Virtual Deadline First"). Its rules, slightly simplified:

- **Virtual runtime.** Every task keeps a virtual runtime: the processor time it has used, scaled by its priority (a higher-priority task's clock runs slower, so it is entitled to more time).
- **Request.** Every task has a **request**: how much processor time it asks for per turn. By default this is the same for every task (2.8 ms on this machine; the kernel derives it from a base value and the number of cores). A program can set its own request with the `sched_setattr` system call, but ordinary programs do not.
- **Virtual deadline** = virtual runtime + request (the request is also scaled by priority).
- **Eligibility.** The kernel tracks the average virtual runtime of the tasks on a core. A task is **eligible** if it has received no more than its fair share, that is, if its virtual runtime is not ahead of that average. A task that has run ahead is not eligible, whatever its deadline.
- **Pick:** among the **eligible** tasks, the one with the **earliest virtual deadline** runs.
- **How long it runs:** until it blocks by itself, or until it has used up its request. Then it gets a new deadline (one request later) and the pick is made again. A task that wakes up may also interrupt the running one if the newcomer is eligible and has an earlier deadline.
- **Sleepers** keep a limited amount of "lag" (credit or debt) when they sleep, so a task cannot bank unlimited credit by sleeping.

::: analogy
Each customer gets a ticket with a "serve by" time. The ticket time is later for customers who have already been served a lot (fairness) and later for customers who ask for a long service (they wait longer but are then served longer). The cashier serves the earliest ticket, but only among customers who have not already had more than their fair share of the cashier's time (the *eligible* ones). A customer who asks for a **short** service gets an **earlier** ticket: quick customers go first. In Linux, though, every customer asks for the same 2.8 ms unless they say otherwise, and almost nobody does.
:::

So in EEVDF there is no separate "time slice" setting: **the request is the slice**, and it decides both how soon a task runs (through its deadline) and how long it runs before the next pick. Linux applies the same request to everyone. This is the lever the project uses: instead of 2.8 ms for every task, set each task's request from its predicted remaining burst. A short predicted burst gives an early deadline and a short turn; a long one gives a later deadline and a longer turn.

::: def
In the rest of this guide, "slice" means exactly this per-turn **request**. "Fixed 3 ms slices" in our scheduler is the equivalent of EEVDF's default of everyone requesting about 3 ms (2.8 ms on this machine).
:::

## How scheduling quality is measured

- **Throughput:** work done per second (higher is better).
- **Wakeup latency:** from the moment a task wakes up until it actually runs (lower is better).
- **Request latency:** for a server, from the moment a request arrives until it is finished (lower is better).
- **Percentiles.** Latencies vary a lot, so they are reported as percentiles. The **median (p50)** is the typical case: half of the requests are faster. The **p99** is the tail: 1 request in 100 is slower than this. Users notice tails, so p99 is usually the number that matters most.
- **Migrations:** how often a task moves to a different core. Moving loses the data the old core had cached, so many migrations slow programs down.

# System overview

![The whole system. Phase 1 (top) is done once, offline. Phase 2 (middle) is the live system: applications, our scheduler in the kernel, the BurstNet agent in user space, and the shared BPF maps between them. Phase 3 (right) loads each scheduler configuration and benchmarks it.](../01_system_diagrams/out/00_system_overview.svg){style="max-height:228mm"}

| Component | Where | Language | Role |
|---|---|---|---|
| ProcWatch | `procwatch/` | C + eBPF | records every scheduling event while a workload runs |
| capture_workloads.sh | `procwatch/` | shell | runs 8 standard workloads, one 60-second recording each |
| check_trace.py | `procwatch/` | Python | checks every recording for lost events and inconsistencies |
| features.py | `ml/neural_net/` | Python | turns raw events into one training row per enqueue |
| train.py | `ml/neural_net/` | Python (PyTorch) | trains BurstNet and compares it with six baseline predictors |
| sim_table.py | `ml/neural_net/` | Python | simulates the table-based deployment offline to choose its design |
| export_table_spec.py | `ml/neural_net/` | Python | writes the chosen table layout for the agent |
| burst scheduler | `scheds/burst/` | C + eBPF (sched_ext) | the scheduler; slice rule is selectable |
| agent.py | `ml/neural_net/` | Python (NumPy) | runs BurstNet every 16 ms and writes prediction tables into the kernel |
| run_scheds.sh, benchmark.py, compare.py | `benchmark/` | shell, Python | load each configuration, run the benchmarks, compare results |
| figures, diagrams, these documents | `graphs/` | Octave, Graphviz | everything for the report |

# Phase 1a: recording what the scheduler does (ProcWatch)

## Purpose

To learn how long programs compute, we first need examples: a detailed recording of real scheduling behaviour. **ProcWatch** is an eBPF program that attaches to five points inside the Linux scheduler and writes down every event, with a nanosecond timestamp.

| Event | Fires when | Main information recorded |
|---|---|---|
| switch | a core switches from one task to another | which tasks, their priority, the outgoing task's state, how many tasks are queued on that core |
| waking | a task is being woken | who woke it (another task, or an interrupt) |
| wakeup / new task | a task is placed in a queue | when, on which core, whether it is a brand-new task |
| exit | a thread ends | its total processor time |

![How ProcWatch records. The kernel part (orange) runs on every event on every core and must be very cheap; the user-space reader (blue) writes the records to CSV files.](../01_system_diagrams/out/01_procwatch.svg){style="max-height:200mm"}

## Design choices and why

- **Record raw events only; compute everything else later.** Durations, bursts and history are reconstructed offline (chapter 4). *Why:* new features can be tried without recording again, and the recording itself stays simple and verifiable.
- **No per-task bookkeeping inside the kernel.** An earlier version kept a "start time per task" table in the kernel. It had two bugs: every core's idle task has the same id (0), so the cores overwrote each other's entries and produced impossible negative durations; and the table silently dropped entries when it filled up. *Why the fix works:* durations are now rebuilt exactly from each core's ordered timeline.
- **Batched hand-over to user space.** Records go into a 64 MiB ring buffer. The reader is only woken when 1 MiB is waiting (or every 100 ms). *Why:* the earlier version woke the reader on every event, so the recorder itself caused about half of all the switches it recorded. A measuring instrument must not dominate what it measures.
- **Count lost events in the kernel.** If the buffer is full, the event is counted as dropped. *Why:* data quality can then be checked, not assumed.
- **Validate every recording** with `check_trace.py`: lost events must be 0, gaps in each core's timeline about 0, and the rebuilt run times must agree with the kernel's own CPU-time counters to within about 1 %.

## The recordings

Eight standard workloads were recorded for about 60 seconds each on the same machine (Intel Core i5-8250U laptop, 4 cores / 8 hardware threads, Linux 7.3.5), with ProcWatch running alongside. They were chosen to cover very different behaviours:

| Workload | What runs | What it represents | Enqueues in dataset | Share that are requeues |
|---|---|---|---|---|
| idle | nothing but the desktop | background noise of a quiet system | 19,323 | 1 % |
| cpu-oversub | 16 workers at 60 % load on 8 cores | more demand than capacity, with short pauses | 209,415 | 91 % |
| cpu-saturated | 12 workers that never stop | pure number-crunching | 130,722 | 82 % |
| matrix | 8 matrix-multiplication workers | cache-heavy computing | 40,126 | 51 % |
| schbench | request/response threads | a server answering requests | 364,950 | 71 % |
| messaging | groups of tasks sending each other messages | chat-like, many tiny bursts | 1,903,000 | 19 % |
| pipe | two tasks passing a token back and forth | the extreme of tiny bursts | 1,000,581 | 0.1 % |
| mixed | a server next to CPU- and disk-heavy work | a realistic busy machine | 372,466 | 30 % |

The recordings themselves are never modified. Everything derived from them (chapter 4) can be regenerated with one command (appendix A).

::: warn
ProcWatch adds some overhead, so the recordings show behaviour "with tracing enabled". ProcWatch was **not** running during the scheduler benchmarks of chapter 10.
:::

# Phase 1b: from events to training data

## Runs, bursts and enqueues

![One task over time. A burst is all the processor time from a wakeup until the task blocks again, possibly split into several runs by preemptions. Predictions are made at each enqueue.](../01_system_diagrams/out/08_concept_burst.svg)

::: def
- A **run** is one uninterrupted stretch on a core.
- A **CPU burst** is the total processor time a task uses from a wakeup until it next **blocks** (goes to sleep by itself), summed over all its runs. Time spent waiting in a queue does not count.
- The **remaining burst** at an enqueue is the part of the burst still to come: at the wakeup it is the whole burst; at a requeue it is what is left after the time already used.
- A task **blocked** at a switch if it was not preempted and its state shows it is waiting (`preempt == 0` and `prev_state != 0` in the recording). Any other switch-out means it was preempted and its burst continues.
:::

![How features.py turns one recording into training rows.](../01_system_diagrams/out/02_dataset.svg){style="max-height:215mm"}

## What is predicted, and why in this form

- **The target is the remaining burst, at every enqueue** (wakeups *and* requeues). *Why not only at wakeups?* A CPU-bound task wakes up once and then computes for the whole recording. Predicting only at wakeups gave it a single example, usually cut off by the end of the recording: in the cpu-saturated recording the number-crunching program contributed 36 examples instead of 102,502. Predicting at every requeue fixes this, and it matches what a scheduler does: it chooses a slice at every enqueue.
- **Capped at 100 ms.** A CPU-bound task may never block, so its "remaining burst" is unbounded or unknown. Anything longer than 100 ms is treated as "100 ms", which is far longer than any slice anyway.
- **Predicted on a logarithmic scale (log₂).** Bursts range from about 5 µs to over 100 ms, a factor of 20,000. Being off by 10 µs is a disaster for a 10 µs burst and irrelevant for a 50 ms one. On a log scale an error is a *factor*: an error of 1 means "off by 2×", 2 means "off by 4×", whichever direction.
- **Cut-off bursts.** If a burst is still running when the recording ends, its remaining time is unknown. Its rows are kept only if at least 100 ms was seen after them (then the capped target is known exactly); otherwise they are dropped.

## The 24 input features

Every feature uses only information available **at the moment of the enqueue**, and all of them can be maintained cheaply inside the kernel (averages that need only a bit shift, logarithms that need only a "highest set bit" instruction).

| Group | Features | Intuition |
|---|---|---|
| this enqueue | wakeup or requeue; time already run in this burst; times preempted in this burst; number of tasks on this core | "a task that has already run 50 ms is probably a long runner" |
| the wakeup that started this burst | how long it slept; is it a brand-new task; who woke it (same program? an interrupt?) | "woken by a network interrupt after a long sleep: probably a short reply" |
| the task itself | priority (nice level); scheduling class | low-priority batch work tends to run long |
| history of earlier bursts | last three bursts; a fast and a slow running average; how variable it is; how often it was preempted; typical sleep length; whether the last burst ended waiting for disk | "this task's last 10 bursts were all about 10 µs" |

Program **names are deliberately not used**. Thread names often contain numbers (`worker-1412`), and a model that learned names would fail on programs it has never seen. The history features capture the same information in a general form.

**Result:** `enqueues.csv`, **4,040,583 rows** from the 8 recordings, each with 24 inputs and the target. Figure 1 of the companion document shows the distribution of the target.

# Phase 1c: the model, BurstNet

## What the network is

BurstNet is a **small neural network**: a function that turns the 24 numbers describing an enqueue into one number, the predicted log₂ of the remaining burst.

- First, each input is standardised (shifted and scaled so all inputs have a similar range).
- Then two **hidden layers** of 32 units each. Each unit computes a weighted sum of its inputs and keeps it only if it is positive (the "ReLU" rule). This is what lets the network learn *combinations* such as "long sleep **and** woken by an interrupt **and** short history ⇒ short burst", which a straight-line formula cannot express.
- Finally one output unit gives the prediction.

In total it has **1,889 adjustable numbers (weights)**. It was kept deliberately small so it is fast and could later be rewritten with integer arithmetic to run inside the kernel itself.

::: analogy
Training is like a student doing millions of practice questions with the answers at the back. After each batch of questions, the student slightly adjusts their rules of thumb to make fewer mistakes. A separate set of questions they never practise on (the *validation set*) shows when they have stopped improving and started memorising instead.
:::

![Training and evaluation.](../01_system_diagrams/out/03_training.svg){style="max-height:210mm"}

## Training choices and why

| Choice | Value | Why |
|---|---|---|
| data split | each recording split **by time**: first 70 % train, next 15 % validation, last 15 % test | the test data is always "the future" of the training data, as it would be in real use; a random split would let the model peek at neighbouring moments |
| balancing | at most 300,000 training rows per recording | otherwise messaging (1.9 M rows) would dominate and the model would mostly learn one workload |
| loss | mean absolute log₂ error ("L1") | predicts the *median* remaining burst, is robust to rare extreme values, and is exactly the error measure reported |
| optimiser | AdamW, learning rate 0.001, batches of 1,024 rows, small weight decay | standard, reliable settings |
| stopping | stop after 8 epochs without validation improvement, keep the best | prevents over-fitting; the best epoch was 7, training stopped at 15 (figure 2) |

## The baselines it is compared with

A neural network is only interesting if it beats simpler methods. Six were implemented on exactly the same data:

| Baseline | How it predicts | Origin |
|---|---|---|
| global median | always the same value | "knows nothing" reference |
| previous burst | the task's last burst | classic shortest-job-first approximation |
| fast / slow average | running average of past bursts (weights 1/2 and 1/8) | the textbook "exponential averaging" estimator |
| "ran long, runs long" | at a wakeup, the slow average; at a requeue, the time already run | the intuition behind multi-level feedback queues (MLFQ) |
| linear regression | best straight-line formula of the same 24 features | shows what the non-linear network adds |

## How accuracy is measured

- **Mean |log₂ error|** (lower is better). Example: predicted 2 ms, actual 1 ms → error 1. Predicted 250 µs, actual 1 ms → error 2.
- **Within 2×:** share of predictions within a factor of 2 of the truth.
- **Too short:** share of predictions more than 2× too short. This is the costly direction for a slice: it causes extra preemptions.
- **Long bursts (≥ 1 ms remaining)** are reported separately. For a 20 µs burst any slice works; the slice only matters when the task would actually use it up. 21 % of test enqueues are long.

## Results (test set: 606,091 enqueues never seen in training)

| Predictor | Mean error, all | Within 2×, all | Mean error, ≥ 1 ms | Within 2×, ≥ 1 ms |
|---|---|---|---|---|
| global median | 3.39 | 17 % | 9.31 | 0 % |
| previous burst | 1.79 | 64 % | 3.92 | 42 % |
| fast average (1/2) | 1.59 | 61 % | 2.48 | 49 % |
| slow average (1/8) | 1.73 | 54 % | 2.31 | 50 % |
| "ran long, runs long" | 1.49 | 57 % | **1.00** | 64 % |
| linear regression | 1.40 | 54 % | 1.85 | 43 % |
| **BurstNet** | **0.92** | **72 %** | 1.01 | **74 %** |

Per workload (mean error; lower is better):

| Workload | slow average | "ran long" rule | BurstNet |
|---|---|---|---|
| cpu-oversub | 0.23 | **0.21** | 0.27 |
| cpu-saturated | 6.89 | **0.40** | 0.42 |
| idle | 0.91 | 0.91 | **0.84** |
| matrix | 4.82 | 0.89 | **0.88** |
| messaging | 2.16 | 2.14 | **1.34** |
| mixed | 1.50 | 1.67 | **0.87** |
| pipe | 0.37 | 0.37 | **0.18** |
| schbench | 2.12 | 2.26 | **1.34** |

## What these results mean

- **Overall, BurstNet is clearly the best predictor**: error 0.92 against 1.40 for the next best. Since linear regression uses the same 24 inputs and reaches only 1.40, the gain comes from the network's ability to combine features non-linearly, not from the features alone.
- **On long bursts it ties with the "ran long, runs long" rule** (1.01 against 1.00), though it is within 2× more often (74 % against 64 %). The reason is simple: for a program that has already computed for a long time, "it will continue" is almost always right, and a network cannot do much better than that.
- **Where behaviour is mixed or varied** (servers, messaging, the mixed workload) no single rule works and BurstNet wins clearly. **For pure number-crunching** a simple rule is just as good.
- The textbook average fails completely on CPU-bound work (error 6.9 ≈ off by a factor of 120): it averages over bursts that never end.

::: report
State the long-burst tie honestly. It matters for chapter 11: the bursts where the slice matters are exactly the ones where BurstNet has no advantage over a one-line rule.
:::

# Phase 1d: how to use the network in a scheduler

## The timing problem

A scheduler must choose a slice at every enqueue, often hundreds of thousands of times per second, and it must decide in about a microsecond. BurstNet runs in Python (user space). Asking a user-space program a question and getting the answer back takes roughly 10–50 µs, longer than most bursts themselves (5–20 µs). So **the kernel cannot simply ask the network at every enqueue.**

## The options considered

| Option | Idea | Verdict |
|---|---|---|
| ask user space at every enqueue | kernel waits for the network's answer | rejected: the waiting would cost more than the bursts being scheduled |
| network inside the kernel | rewrite BurstNet with integer ("fixed-point") arithmetic as eBPF code | possible future work; requires retraining and a careful port, so it was postponed |
| **prediction tables** (chosen) | a user-space **agent** computes, every few milliseconds, a small table of answers for each task; the kernel only looks up one entry | chosen: the trained network is used unchanged, and the kernel's work is one table lookup |

## How a prediction table works

The difficulty is that some inputs (how long the task just slept, how long it has already run, how many tasks are on the core) are only known **at the enqueue itself**, which the agent cannot see in advance. The solution: these exact values are what the kernel uses to **choose the cell**. The agent computes the answer for every cell in advance; the kernel, which knows the exact values at that moment, picks the matching cell.

![A prediction table (illustrative values). The agent knows the task's history and fills in every case; the kernel knows the exact situation at the enqueue and reads one cell.](../01_system_diagrams/out/09_concept_table.svg)

- **Wakeup part (70 cells):** 14 rows for how long the task slept (13 ranges, each a factor of 4 wide, plus "no previous sleep") × 5 columns for the number of runnable tasks on the core (0, 1–2, 3–6, 7–14, 15+).
- **Requeue part (325 cells):** 13 ranges of time already run × 5 levels of "times preempted, compared with what is typical for that run time" × the same 5 queue columns.
- **395 cells × 4 bytes ≈ 1.6 KB per task.** Every cell index is computed with integer arithmetic only (a "highest set bit" instruction and a few additions), which is exact and fast in the kernel.

## Choosing the table design (the offline simulation)

Tables lose some accuracy in two ways: values are grouped into ranges instead of being exact, and the task's history is only as fresh as the last refresh. To measure the loss before building anything, `sim_table.py` replays the test data in time order, as the deployed system would have seen it: for each enqueue it uses the task's state at the last refresh, picks the cell from the exact values, and compares the table's answer with the truth.

![The table simulation.](../01_system_diagrams/out/04_table_sim.svg){style="max-height:190mm"}

Five designs were compared, from simplest (A: indexed by sleep length and run time only) to richest (D: also by preemption count and queue length; E: like D with ranges twice as wide, so half the size). Results for the chosen design E (mean log₂ error, test set):

| Predictor | All enqueues | Bursts ≥ 1 ms |
|---|---|---|
| BurstNet with exact inputs | 0.91 | 1.00 |
| design E, table refreshed just before each enqueue | 1.00 | 1.06 |
| **design E, refreshed every 16 ms (chosen)** | **1.13** | **1.03** |
| design E, refreshed every 64 ms | 1.17 | 1.04 |
| design E, refreshed every 1 s | 1.46 | 1.20 |
| "ran long, runs long" rule | 1.50 | 1.00 |

**Why design E and 16 ms:**

- Indexing by preemption count and queue length matters: without them (design A) long-burst accuracy falls to the level of the simple rule. Grouping values into ranges costs almost nothing.
- Design D is only about 0.01 better than E but twice the size.
- At 16 ms the table keeps most of BurstNet's advantage overall (1.13 against 1.50 for the rule) and all of it on long bursts. Refreshing more often gains little and costs more processor time.

::: warn
The simulation ignores how long the agent itself takes to compute, and it replays behaviour recorded under Linux's default scheduler. Under a different scheduler, preemptions (and therefore requeue counts) happen differently. Both limitations turned out to matter (chapter 11).
:::

# Phase 2: our scheduler

## Why build a scheduler at all

To test whether better slices help, everything except the slice must stay identical. Changing Linux's own scheduler would require rebuilding the kernel for every experiment. Instead, a complete scheduler was written as a **sched_ext** eBPF program, called **burst**. It can be loaded and unloaded in a second, the kernel removes it automatically if it misbehaves, and its **slice rule is a command-line option**. All configurations in chapter 10 are this same scheduler with a different slice rule.

## How it decides

The ordering imitates Linux's EEVDF (chapter 2):

- **Virtual runtime:** each task's processor time, scaled by its priority.
- **Virtual deadline** = virtual runtime + slice (the request, scaled by priority), as in EEVDF. **A shorter slice gives an earlier deadline.** This is how a prediction changes behaviour: a task predicted to need little is served sooner.
- **One queue per core, ordered by deadline.** A core runs the earliest deadline in its own queue.
- **Wakeup preemption:** a task that wakes up with an earlier deadline than the task running on its core interrupts it immediately. If that fails, it looks for the core whose running task has the latest deadline and interrupts that one.
- **Limited credit for sleepers:** a task that slept for a long time may jump ahead of others, but by at most 6 ms worth of credit, so long sleepers cannot starve everyone else.
- **No idle core while work waits:** a waking task that finds an idle core runs there at once; a task that would wait behind others is sent to an idle core; a core with nothing to do takes work from the longest queue.

![What the scheduler does at each event: a task waking up or being requeued (A), a core needing work (B), a task stopping (C). In table mode the slice is read from the task's prediction table, and the task's history is exported for the agent at the end of each burst.](../01_system_diagrams/out/05_scheduler.svg)

## The slice rules

| Rule | Slice asked for at each enqueue |
|---|---|
| fixed | always 3 ms (close to the 2.8 ms request every task gets by default under Linux's EEVDF here) |
| "ran long, runs long" | at a requeue: the time already run in this burst; at a wakeup: the slow average of past bursts |
| BurstNet tables | the prediction read from the task's table (or a general table for tasks the agent has not seen yet) |

The predicted rules are limited to between 0.25 ms and 12 ms. The "capped" variants use 3 ms as the upper limit instead, so they can only **shorten** slices, never lengthen them.

## A design decision made from measurements: one queue per core

The first version used **a single shared queue** for all 8 cores (simpler, and globally "fair"). The benchmarks showed it was a mistake:

- tasks moved between cores about **350 times more often** than under Linux's scheduler (35,714 against 102 migrations in the CPU benchmark), losing their cached data every time;
- server requests were much slower (p99 124 ms against 33 ms).

A diagnostic run showed why: when a task woke up and interrupted a core, that core took whichever of the ~10 waiting tasks had the earliest deadline, usually *not* the task that had just woken. The interruption achieved nothing for the woken task and disturbed the running one.

::: analogy
One long line for 8 cashiers means you are served by whichever cashier is free, so no cashier ever remembers your order. Worse, when you call "excuse me, I only have one item!", a cashier stops, but then serves whoever has waited longest instead of you. With one line per cashier, you stay with "your" cashier, and when you interrupt, you are the one who is served.
:::

The second version (the one used for all results) has **one queue per core**, like Linux. Migrations fell from 35,714 to 28 and the slowest server requests became twice as fast. The first version's results are kept (`results/v1_global_queue_*`) as evidence for this decision.

## Differences from Linux's EEVDF

Our scheduler is a simplified EEVDF, written in a few days, and it differs from the real one in ways that matter for chapter 11:

- no **eligibility** check: our scheduler simply runs the earliest deadline, while EEVDF skips tasks that have run ahead of their fair share, even when their deadline is earlier;
- simpler **load balancing** (only "steal when idle", no periodic rebalancing across cores);
- none of the many protections EEVDF has accumulated, such as letting a running task finish a minimum amount of work before a wakeup can interrupt it.

# Phase 2: the BurstNet agent

The agent is the user-space program that keeps every task's prediction table up to date while the scheduler runs.

![The agent's loop. It reads all task states in one operation, recomputes the tables of the tasks that changed, and writes them back in one operation.](../01_system_diagrams/out/06_agent.svg){style="max-height:205mm"}

## How kernel and agent exchange information

Three shared BPF maps connect them:

| Map | Written by | Read by | Contents |
|---|---|---|---|
| task_state | scheduler | agent | for each task: its history (last 3 bursts, averages, preempted share, …) and the context of its last wakeup; a counter that increases on every change |
| pred_tables | agent | scheduler | for each task: the 395 predicted remaining bursts |
| table_cfg | agent (once) | scheduler | the typical preemption counts used to index the table, and a general table for tasks not yet seen |

Each table carries the task's start time, so a new task that happens to reuse an old task's id never picks up the dead task's predictions.

## Checks that it computes the right thing

- The scheduler's bookkeeping uses **exactly the same definitions** as the training data (chapter 4), checked line by line.
- The agent's network (NumPy) gives the same results as the trained PyTorch model, to within 0.000006.
- 5,000 real test enqueues were replayed through the agent, with the table cell chosen by the same integer arithmetic as the kernel. Its predictions matched the offline simulation's to within 0.001 (log₂ units).
- When the agent stops, it deletes all tables, so the scheduler falls back to 3 ms slices.

## Speed and cost

- A first, straightforward version needed about 0.6 ms per task. Two changes made it about 7× faster: using a faster maths library, and precomputing the part of the network's first layer that depends only on the table cell (it is the same for every task). Result: about **0.085 ms per changed task**, matching the simulation's estimate.
- In the first live test the agent slowed down badly when all cores were busy (refreshes took 36 ms instead of 2 ms). Cause: the maths library started one helper thread per core, and these threads spin-wait for each other, which on a fully busy machine wastes processor time and steals it from the workload. Forcing a single thread fixed it.
- During the benchmarks the agent held its 16 ms rhythm (about 60 refreshes per second, about 5 % of refreshes late) and used about **17 % of one core** (about 2 % of the whole 8-core machine).

# Phase 3: how the schedulers were compared

![The benchmark procedure. Every configuration is checked to have stayed active for its whole run; otherwise its results are marked invalid.](../01_system_diagrams/out/07_benchmark.svg){style="max-height:200mm"}

## The four benchmarks

| Benchmark | What runs (30 s) | What it represents | Main measurements |
|---|---|---|---|
| cpu | 16 workers at 60 % load on 8 cores (stress-ng) | more demand than capacity | work done per second; migrations |
| matrix | 8 matrix-multiplication workers (stress-ng) | cache-heavy number-crunching | work done per second |
| schbench | 2 message threads handing requests to 8 workers | a busy server | wakeup latency, request latency, requests per second |
| mixed | a smaller server (1 × 4) next to busy CPU and disk workers | a realistic mixed machine | the same as schbench |

Each benchmark was run **3 times** per configuration, and results are reported as the mean (with the standard deviation in the raw tables). The machine and settings were the same for every configuration. For every configuration that used our scheduler, the script checked afterwards that it had stayed loaded the whole time (and that the agent was still alive); no run was invalid.

## The configurations

| Configuration | Purpose |
|---|---|
| Linux's default (EEVDF) | the reference |
| our scheduler, fixed 3 ms | our scheduler without any prediction: isolates the effect of the scheduler itself |
| "ran long" rule, and capped at 3 ms | the best hand-written rule from phase 1 |
| BurstNet slices, and capped at 3 ms | the actual experiment |
| agent overhead only ("dry run") | the agent runs and does all its work, but the scheduler ignores it: isolates the cost of running the agent |

# Results

All numbers are means of 3 runs. "Better" is marked for each row: ↑ higher is better, ↓ lower is better. Units: µs = microsecond (millionth of a second), ms = millisecond.

## Overview table

Figures 9–17 (`graphs/03_scheduler_results/`) show these results as charts; the *Guide to figures 9–17* explains each one.


| | EEVDF | fixed 3 ms | "ran long" | "ran long" capped | BurstNet | BurstNet capped | agent only |
|---|---|---|---|---|---|---|---|
| **cpu**: work/s ↑ | 6,108 | 6,039 | 6,018 | 6,074 | 6,021 | 5,986 | 6,036 |
| **matrix**: work/s ↑ | 12,641 | 12,602 | 12,407 | 12,736 | 12,420 | 12,438 | 12,612 |
| **schbench**: wakeup p50 ↓ | 52 µs | 11 µs | 10 µs | 1,923 µs | 10 µs | 10 µs | 18 µs |
| wakeup p99 ↓ | 2.8 ms | 5.3 ms | 11.1 ms | 5.4 ms | 9.7 ms | 5.3 ms | 8.3 ms |
| request p99 ↓ | 33 ms | 58 ms | 93 ms | 53 ms | 86 ms | 82 ms | 72 ms |
| requests/s ↑ | 619 | 585 | 538 | 605 | 564 | 554 | 587 |
| **mixed**: wakeup p99 ↓ | 399 µs | 48 µs | 50 µs | 63 µs | 1,565 µs | 2,089 µs | 1,929 µs |
| request p99 ↓ | 13.1 ms | 23.8 ms | 28.7 ms | 28.5 ms | 26.3 ms | 28.8 ms | 25.0 ms |
| requests/s ↑ | 427 | 382 | 359 | 362 | 356 | 339 | 357 |

## Result 1: our scheduler itself (fixed slices) against Linux

- **Throughput: equal.** On both computing benchmarks our scheduler is within about 1 % of Linux. It also moves tasks between cores less (28 against 102 migrations).
- **Reacting to wakeups: faster.** The typical wakeup is served in 11 µs instead of 52 µs on schbench, and on the mixed workload 99 % of wakeups are served within 48 µs instead of 399 µs.
- **Slowest requests: worse.** On schbench, 1 request in 100 takes 58 ms or more, against 33 ms with Linux, and about 5–10 % fewer requests are completed per second.

*What it means:* our scheduler interrupts running tasks very eagerly (about 90 % of wakeups interrupt someone). That makes wakeups fast, but a server's worker thread is interrupted in the middle of its request more often, so requests take longer to finish. Linux has protections against exactly this, which our simple scheduler lacks. This gap exists **without** any prediction, so it is not caused by the neural network.

## Result 2: the "ran long, runs long" rule

- **Uncapped, it is the worst rule.** A task that has computed for a while asks for a slice as long as the time it has already run (up to 12 ms). It then keeps a core for a long time while others wait: schbench p99 wakeup 11 ms, slowest requests 93 ms.
- **Capped at 3 ms, it is the best configuration of our scheduler on schbench**: 605 requests/s and p99 request 53 ms, both better than fixed slices. Capping means the rule can only *shorten* slices: tasks that are predicted to finish soon get an early deadline and are served first, but nobody may hold a core longer than before.
- One unexplained anomaly: with the capped rule the *typical* wakeup on schbench takes 1.9 ms instead of about 10 µs, although the tail is unchanged. This has not been investigated.

## Result 3: BurstNet slices

- **BurstNet slices did not beat fixed slices on any benchmark.** On schbench: 564 requests/s and p99 request 86 ms (fixed: 585 and 58 ms). On the mixed workload, the slowest wakeups became much slower: p99 1.6 ms against 48 µs.
- **Capping at 3 ms helped only partly.** Wakeup p99 on schbench returned to the fixed level (5.3 ms), but request latency and throughput did not improve (82 ms, 554 requests/s).
- Throughput on the computing benchmarks stayed within about 1.5 % of fixed slices.

## Result 4: separating the cost of the agent from the effect of the predictions

The "agent only" configuration runs the agent exactly as usual but the scheduler ignores its tables and uses 3 ms for everyone. Comparing three configurations separates the two causes:

| | fixed 3 ms (no agent) | agent only (predictions not used) | BurstNet (predictions used) |
|---|---|---|---|
| mixed: wakeup p99 | 48 µs | **1,929 µs** | 1,565 µs |
| mixed: requests/s | 382 | **357** | 356 |
| schbench: request p99 | 58 ms | 72 ms | 86 ms |
| schbench: requests/s | 585 | 587 | 564 |

- **Mixed workload:** "agent only" is as bad as BurstNet. **The entire slowdown is the cost of running the agent**; the predictions themselves neither helped nor hurt.
- **schbench:** roughly **half** of the increase in slow requests (58 → 72 ms) is the agent's presence, and the other half (72 → 86 ms) plus the loss of requests/s comes from using the predictions as slices.
- **Computing benchmarks:** the agent costs nothing measurable.

# What the results mean

## Why better prediction did not give better scheduling

1. **The deployment has a cost.** The agent is a program that wakes up 60 times per second and computes for a few milliseconds each time, on the same cores as the workload. A latency-sensitive workload notices this directly. This is exactly the concern raised at the start of the project ("will the user-space communication make it pointless?"): on the mixed workload, it is the whole effect.
2. **A prediction is not a slice.** Using "predicted remaining time" directly as the slice gives the longest slices to the tasks that compute the most, and everyone else waits behind them. The hand-written rule suffers the same way, and capping fixes it for the rule. A good prediction needs a good *policy* for using it.
3. **Where the slice matters, BurstNet has no advantage.** Its accuracy advantage is on short bursts, where any slice works because the task blocks long before the slice ends. On long bursts, where the slice is actually used up, it ties with a one-line rule (chapter 6).
4. **The training data came from a different scheduler.** The network learned from behaviour recorded under Linux's scheduler. Under our scheduler, tasks are preempted at different moments and different rates, so some inputs (especially preemption counts) are distributed differently from what the network learned.
5. **The base scheduler is simple.** Linux's EEVDF has years of tuning. Our scheduler already loses some request latency with fixed slices, and slice choices cannot fix problems that lie in the ordering and preemption logic.

::: key
The offline result (BurstNet predicts much better) and the online result (it does not schedule better) do **not** contradict each other. They answer different questions. The project shows that prediction accuracy is necessary but not sufficient: deployment cost and the policy that turns predictions into decisions matter at least as much.
:::

## What would come next

- **Run the network inside the kernel**, rewritten with integer arithmetic. This removes the agent and its cost, which the dry run showed to be the main problem on the mixed workload. It requires retraining a fixed-point version of the network, which can be done on the same data.
- **Use predictions to order tasks, not to lengthen slices**: give tasks predicted to finish soon an earlier deadline, but never a longer slice (the capped rule's success points in this direction).
- **Retrain on data recorded under the new scheduler**, so that the inputs look like what the network learned.
- **Test on workloads never seen in training** (`train.py --holdout-label`), to show the network generalises.
- **Bring the base scheduler closer to EEVDF** (eligibility check, minimum run time before a wakeup may interrupt), so that differences come from the slice rule alone.

::: report
A fair one-paragraph summary: *"A small neural network trained on recorded scheduler events predicts the remaining CPU burst of a task markedly better than classical estimators (mean log₂ error 0.92 against 1.40), but ties with a simple heuristic on the long bursts where the time slice matters. Deployed in a sched_ext scheduler through a user-space agent and per-task prediction tables, its predictions did not improve on fixed time slices. A control experiment attributes the degradation partly to the agent's own processor use and partly to the policy of using the predicted remaining burst directly as the slice length."*
:::

# Limitations

- **One machine.** All recordings and benchmarks come from one laptop (Intel Core i5-8250U, 8 hardware threads). Laptops vary their clock speed with temperature and power, which adds noise.
- **Short recordings and few runs.** Each recording lasts about 60 s; each benchmark ran 3 times for 30 s. Small differences (a few percent) between configurations are within the noise; the conclusions above rest on the large differences only.
- **Synthetic workloads.** The benchmarks are standard test programs, not real applications.
- **Recordings made with tracing enabled** and under Linux's own scheduler (chapter 5, chapter 11).
- **No held-out-workload test yet.** Every workload appears in training (with test data taken from later in time). A stricter test would hold out whole workloads.
- **Simplified base scheduler** (chapter 8).
- **The simulation of tables** ignored the agent's compute time; the benchmarks then showed that this time matters.

# Glossary

| Term | Meaning |
|---|---|
| agent | the user-space program that runs BurstNet and writes prediction tables (agent.py) |
| baseline | a simple prediction method used for comparison |
| BPF map | a table in kernel memory shared between an eBPF program and user-space programs |
| burst (CPU burst) | processor time a task uses from a wakeup until it blocks again |
| BurstNet | the project's neural network: 24 inputs → 32 → 32 → 1 output |
| context switch | a core changing from one task to another |
| core (CPU) | one processing unit; this machine has 8 (4 physical cores with 2 threads each) |
| deadline (virtual) | virtual runtime + slice; the task with the earliest one runs first |
| eBPF | safe, verified programs loaded into the running Linux kernel |
| EEVDF | Earliest Eligible Virtual Deadline First: Linux's default scheduler since 6.6; runs the eligible task with the earliest virtual deadline |
| eligible | in EEVDF, a task that has not received more than its fair share of processor time |
| request | in EEVDF, the processor time a task asks for per turn; it sets the deadline and works as the time slice |
| enqueue | putting a task into a queue: after a wakeup or after a preemption |
| epoch | one pass of training over all training data |
| EWMA | exponentially weighted moving average: a running average that weights recent values more |
| kernel | the core of the operating system, with full privileges |
| latency | delay: how long until something happens |
| log₂ error | the error measured as a factor: 1 = off by 2×, 2 = off by 4× |
| migration | a task moving to a different core |
| MLFQ | multi-level feedback queue: a classic scheduler idea, "tasks that have run long are long-running" |
| p50, p99 | median, and the value that 99 % of measurements are below |
| preemption | taking a core away from a task that still wants it |
| remaining burst | the part of the current burst still to come; what BurstNet predicts |
| requeue | putting a preempted task back into a queue |
| sched_ext | Linux feature that lets a whole scheduler be written as an eBPF program |
| slice (time slice) | how long a task may run before the core is offered to another; in EEVDF, the task's request |
| throughput | work completed per unit of time |
| user space | where ordinary programs run, with limited privileges |
| virtual runtime | processor time used, scaled by priority |
| wakeup | a sleeping task becoming ready to run |

# Appendix A: reproducing everything

Commands that need `sudo` are run in a separate terminal.

```sh
# Phase 1a: record the workloads (root), then validate each recording
cd procwatch && make && sudo ./capture_workloads.sh -d 60
for d in traces/*/; do python check_trace.py $d; done

# Phase 1b-1d: dataset, training, table simulation (from ml/neural_net, venv active)
python features.py ../../procwatch/traces/* -o data/enqueues.csv
python train.py data/enqueues.csv --out models/run1
python sim_table.py data/enqueues.csv --model models/run1
python export_table_spec.py data/enqueues.csv --model models/run1

# Phase 2: the scheduler, with or without the agent (root)
make -C scheds/burst
sudo scheds/burst/bin/burst -p table                                  # terminal A
sudo ml/.venv/bin/python ml/neural_net/agent.py                       # terminal B

# Phase 3: benchmarks (root), then the comparison table
sudo benchmark/run_scheds.sh 3 eevdf burst_fixed burst_mlfq burst_mlfq_cap3 \
     burst_table burst_table_cap3 burst_table_dry
python benchmark/compare.py eevdf burst_fixed burst_table burst_table_dry

# Report material
graphs/build_all.sh        # diagrams, figures 1-17 and these PDFs (see graphs/README.md)
```

# Appendix B: where things are

| Path | Contents |
|---|---|
| `procwatch/` | the recorder, workload script, validator, recordings (`traces/`) |
| `ml/neural_net/` | dataset builder, training, simulation, agent, trained model (`models/run1/`) |
| `scheds/burst/` | the scheduler (`burst.bpf.c` kernel part, `burst.c` loader, `burst_table.h` shared layout) |
| `benchmark/` | benchmark scripts and results (`results/<configuration>/`) |
| `graphs/01_system_diagrams/` | the block diagram and flowcharts in this guide (`src/` sources, `out/` SVG/PDF/PNG) |
| `graphs/02_prediction_results/` | figures 1–8: prediction accuracy and table simulation (before the scheduler) |
| `graphs/03_scheduler_results/` | figures 9–17: benchmark results of the scheduler configurations |
| `graphs/04_documents/` | this guide and the two figure guides (Markdown sources and PDFs) |
