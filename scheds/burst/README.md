# burst: EEVDF-like sched_ext scheduler with a pluggable slice policy

This is the scheduler the learned model will plug into. On its own, it is an
EEVDF-like scheduler whose **time-slice policy** is the only thing that
changes between experiments:

| Policy | Slice asked for at each enqueue |
|---|---|
| `fixed` | always `-s` (default 3 ms, the kernel's EEVDF base slice on 8 CPUs) |
| `mlfq` | the predicted remaining burst, clamped to `[-m, -M]`: at a wakeup, the EWMA (α = 1/8) of the task's past bursts; at a requeue, the time it has already run in this burst |
| `table` | BurstNet's predicted remaining burst, clamped to `[-m, -M]`, looked up in a per-task table written by the userspace agent (see below). Without an agent it falls back to `-s` |
| `table_dl` | the same prediction, but it sets only the **deadline** (vruntime + prediction): every task runs for the fixed `-s` slice. A wrong prediction only changes the order, never how long a task holds the CPU (the idea of scx_rustland's AI branch) |

## How it schedules

* **Virtual runtime.** Each task's vruntime grows with the CPU time it uses,
  divided by its weight (nice 0 = 100). So higher-priority tasks accumulate it
  more slowly.
* **Virtual deadline.** At every enqueue, the task asks for a slice and gets
  `deadline = vruntime + slice × 100 / weight`.
* **One queue per CPU, ordered by deadline**, like EEVDF's per-CPU run
  queues. A CPU runs the earliest deadline in its queue. A task asking for a
  short slice is served sooner; a task asking for a long slice runs longer once
  it runs, but waits more. This is the lever the predicted burst controls.
* **Placement keeps caches warm.** A preempted task stays on its CPU.
* **Wakeup preemption.** A woken task goes to its previous CPU if it can
  preempt the task running there (earlier deadline). Otherwise it goes to the
  CPU whose running task has the latest deadline, if it can preempt that one.
  Otherwise it queues on its previous CPU.
* **Sleeper credit is capped.** A woken task's vruntime is raised to at least
  `vtime_now − lag` (`-l`, default 6 ms), so long sleepers can't bank
  unlimited credit.
* **No CPU idles while work waits.** A waking task that finds an idle CPU
  runs there immediately. A task that would wait behind others is sent to an
  idle CPU if there is one. A CPU whose queue is empty steals from the longest
  queue.

**Differences from the kernel's EEVDF**, to mention in the report:
* there is no eligibility check (lag ≥ 0);
* load balancing is simpler: stealing when idle only, with no periodic
  balancing;
* `vtime_now` follows the vruntime of tasks as they start running, instead of
  the queue's weighted average vruntime.

**Design note.** A first version used one global queue. The benchmark showed
about 350× more CPU migrations than EEVDF and 4× worse schbench request p99.
Preemption kicks fired for about 75% of wakeups, but the kicked CPU ran
whichever of the ~10 queued tasks had the earliest deadline, usually not the
woken task. Per-CPU queues are meant to fix both problems (see the benchmark
results in `benchmark/results/`).

The scheduler tracks bursts with the same definitions as the training data:
* a **burst** is the CPU time from a wakeup until the task blocks again;
* a **requeue** is an enqueue after being preempted while still runnable.

## Table mode (option B)

`-p table` connects the scheduler to the userspace BurstNet agent through
three BPF maps, pinned in `/sys/fs/bpf/burst/`. The layout is defined once in
`burst_table.h` and is shared by both sides.

| Map | Written by | Contents |
|---|---|---|
| `task_state` | BPF | per thread: wakeup context (sleep length, new task, waker) and burst history (last 3 bursts, EWMAs, preempted share, I/O wait), with the same definitions as `ml/neural_net/features.py`; `seq` increments on every change |
| `pred_tables` | agent | per thread: 395 predicted remaining bursts (ns), one per table cell (design E of `sim_table.py`) |
| `table_cfg` | agent, once | the requeue-count offsets per elapsed bucket and a global fallback table |

At each enqueue BPF computes the cell from exact values:
* **wakeup:** sleep-length bucket × runqueue bin;
* **requeue:** elapsed bucket × requeue-count offset × runqueue bin.

It then reads the slice from the task's own table, falling back to the global
table, and to `-s` if there is neither. Both tables carry the task's start time,
so a reused thread id never picks up a dead task's table. The stats line
shows which source each slice came from.

## Build and run

```sh
make                          # needs clang, bpftool, libbpf
sudo ./bin/burst              # fixed 3 ms slices
sudo ./bin/burst -p mlfq      # MLFQ-style slices
sudo ./bin/burst -p table     # BurstNet tables (start the agent too)
sudo ./bin/burst -h           # all options
```

Every second it prints:
* wakeups/s and the share that found an idle CPU;
* requeues/s;
* preemption kicks/s;
* steals/s (tasks taken from another CPU's queue);
* idle kicks/s (tasks sent to an idle CPU);
* the average slice asked for at wakeups and at requeues.

Press Ctrl-C to detach. The kernel switches back to EEVDF immediately.

If the scheduler misbehaves, sched_ext's watchdog unloads it automatically, and
`Alt+SysRq+S` forces it out. Nothing is permanent.

## Benchmark against the default scheduler

```sh
sudo ../../benchmark/run_scheds.sh 3     # eevdf, burst_fixed, burst_mlfq; 3 runs each
```

This takes about 20 minutes and writes `benchmark/results/<config>/`. For less
noisy numbers:
* keep the laptop plugged in;
* close other programs;
* optionally set the CPU governor to `performance` during the runs.
