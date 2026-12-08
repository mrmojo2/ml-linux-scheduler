# burst_eevdf: BurstNet on top of Linux's own EEVDF

No sched_ext scheduler is loaded. Linux's EEVDF does all the scheduling, with its
eligibility rule and lag handling. BurstNet only changes one number per task: its
EEVDF **request** (`sched_setattr`, field `sched_runtime`, Linux ≥ 6.12; the
kernel clamps it to 0.1–100 ms). EEVDF gives a task the virtual deadline
`vruntime + request / weight` and lets it run about one request before it picks
again. A short request means "serve me soon, briefly"; a long one means "I can
wait, but then let me run". Because EEVDF only runs *eligible* tasks (those not
ahead of their fair share), a short request cannot take CPU from others.

| Part | What it does |
|---|---|
| `burst_trace.bpf.c` | tracepoints only (`sched_waking`, `sched_wakeup(_new)`, `sched_switch`, `sched_process_exit`): keeps each task's burst history exactly as `scheds/burst/burst.bpf.c` does, in the same `task_state` map layout (`../burst/burst_table.h`); kernel threads are skipped |
| `burst_trace.c` | loader: pins the map at `/sys/fs/bpf/burst_eevdf/task_state`, prints bursts / wakeups / preemptions per second |
| `ml/neural_net/agent.py --eevdf` | every 16 ms: for each task whose state changed, predicts its burst at its next wakeup (one row per task) and, if it moved by more than ~1.4×, sets it as the task's request, clamped to 250 µs–12 ms (`--min-us`, `--max-us`); policy and nice are kept, RT tasks untouched; on exit every changed task goes back to the default request |

```
make
sudo ./bin/burst_trace &                              # records task states
sudo ../../ml/.venv/bin/python ../../ml/neural_net/agent.py --eevdf [--model models/only_aquarium]
```

Benchmark configurations (`benchmark/run_scheds.sh`): `eevdf_burstnet`,
`eevdf_burstnet_dry` (agent computes, sets nothing: its overhead on EEVDF) and
`eevdf_burstnet_only_<workload>`.

The kernel's default request on the test machine is 2.8 ms (`se.slice` in
`/proc/<pid>/sched`), the same for every task.
