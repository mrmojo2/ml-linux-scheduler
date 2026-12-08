# Experiment log

Every scheduler experiment, in the order it was run, with the command, the
configurations, the results and what they mean. Raw results are in
`results/<configuration>/` (one CSV per benchmark, one row per run, plus the
scheduler and agent logs). All numbers below are means of 3 runs unless stated.

**Comparing across sittings.** Plain EEVDF measured on 6 Dec and again on 8 Dec
(same kernel 7.3.5, same machine, no package changes) differs a lot:
schbench wakeup p50 52 → 447 µs, request p99.9 45 → 67 ms, matrix context
switches 6k → 23k, cpu throughput −1.8 %, matrix −3.3 %. **Only compare
configurations measured in the same sitting.** Each section says which sitting.

| Sitting | Time | Configurations |
|---|---|---|
| A | 6 Dec ~13:15–14:40 | eevdf (now `eevdf_2026-12-06`), burst_fixed, burst_mlfq, v1_* |
| B | 6 Dec ~17:35–17:50 | burst_table, burst_table_cap3, burst_mlfq_cap3 |
| C | 6 Dec ~18:40 | burst_table_dry |
| D | 8 Dec ~17:15–17:30 | burst_table_only_cpu-saturated, burst_table_only_schbench |
| E | 8 Dec ~18:00–18:16 | aquarium: eevdf, burst_fixed, burst_table_dry, burst_table, burst_table_only_aquarium |
| F | 8 Dec ~19:30–19:35 | aquarium: burst_table_dl, burst_table_dl_only_aquarium |
| G | 8 Dec ~19:50–20:00 | aquarium: eevdf, eevdf_burstnet_dry, eevdf_burstnet, eevdf_burstnet_only_aquarium |
| H | 8 Dec ~20:03–20:46 | standard: eevdf, eevdf_burstnet, burst_table_dl (~20:20), eevdf_burstnet_dry (~20:40) |

Benchmarks (`benchmark.py`, 30 s each): **cpu** (stress-ng, 16 workers at 60 %),
**matrix** (stress-ng --matrix 8), **schbench** (-m 2 -t 8), **mixed**
(stress-ng CPU + I/O alongside schbench). **aquarium** (`aquarium/`): WebGL
Aquarium in Chromium, 1000 fish, 8 stress-ng CPU workers at 100 %, frame rate
uncapped, 10 s warm-up + 30 s measured.

---

## 1. Main comparison (6 Dec, sittings A–C)

Figures 9–17 and `graphs/04_documents/scheduler_results_guide.pdf`. Summary:
BurstNet predicts bursts far better offline (MAE 0.92 vs 1.49 for the rule)
but gives no gain over fixed 3 ms slices online; schbench request p99:
EEVDF 33 ms, fixed 58 ms, BurstNet 86 ms.

## 2. Single-workload models (8 Dec)

**Question:** does a model trained on one workload work on others?
(`ml/neural_net/models/only_<workload>/`, trained with
`train.py data/enqueues.csv --out models/only_X --holdout-label <the other 7>`.)

Offline error (MAE log2) on workloads the model never saw; per-workload
values are in each model's `meta.json` (`test_mae_per_label`):

| Trained on | cpu-ov | cpu-sat | idle | matrix | messaging | mixed | pipe | schbench | mean |
|---|---|---|---|---|---|---|---|---|---|
| cpu-oversub | – | 2.39 | 1.36 | 1.67 | 2.54 | 3.48 | 7.54 | 3.12 | 3.16 |
| cpu-saturated | 3.73 | – | 1.01 | 2.25 | 2.09 | 2.51 | 1.76 | 3.45 | 2.40 |
| idle | 12.8 | 12.3 | – | 5.60 | 14.5 | 2.90 | 3.55 | 3.39 | 7.85 |
| matrix | 8.55 | 1.09 | 1.32 | – | 2.70 | 2.69 | 1.64 | 2.94 | 2.99 |
| messaging | 7.22 | 7.52 | 1.05 | 6.12 | – | 2.80 | 2.92 | 2.28 | 4.27 |
| mixed | 3.28 | 4.87 | 0.99 | 2.11 | 1.72 | – | 2.57 | 2.30 | 2.55 |
| pipe | 4.08 | 4.26 | 1.45 | 3.04 | 9.68 | 3.02 | – | 2.96 | 4.07 |
| schbench | 5.65 | 8.82 | 1.36 | 5.15 | 2.08 | 1.80 | 0.92 | – | 3.68 |
| all 8 (run1, time split) | 0.27 | 0.42 | 0.84 | 0.88 | 1.34 | 0.87 | 0.18 | 1.34 | 0.77 |
| "ran long" rule | 0.21 | 0.40 | 0.91 | 0.89 | 2.14 | 1.67 | 0.37 | 2.26 | 1.11 |

Online, sitting D (`sudo ./run_scheds.sh 3 burst_table_only_cpu-saturated burst_table_only_schbench`),
compared with sitting B (BurstNet, all workloads):

| | BurstNet (all) | cpu-saturated only | schbench only |
|---|---|---|---|
| schbench request p99 | 86.3 ms | 86.3 | 80.9 |
| schbench request p50 | 24.0 ms | 25.4 | 21.8 |
| mixed wakeup p99 | 1,565 µs | 870 | 1,992 |
| cpu context switches | 29k | 180k | 225k |
| cpu throughput | 6,021 ops/s | 5,806 | 5,805 |

**Meaning:** single-workload models are 2–4× worse offline but give about the
same latency online. Accuracy is not what limits latency. The cpu-throughput
drop is at least partly the sitting (EEVDF itself lost 1.8 % between 6 and 8 Dec).

## 3. WebGL Aquarium, BurstNet setting the slice (8 Dec, sitting E)

Training data for the aquarium model: `procwatch/traces/aquarium` (125 s,
`sudo ./capture_workloads.sh -d 120 aquarium`, on EEVDF), dataset
`ml/neural_net/data/aquarium.csv` (1.18 M enqueues), model
`models/only_aquarium` (test MAE 0.66 on the last 15 % of the recording; run1
on the same data 1.07, "ran long" rule 0.83).

`sudo ./run_scheds.sh --aquarium 3 eevdf burst_fixed burst_table_dry burst_table burst_table_only_aquarium`

| Configuration | FPS | 1 % low FPS | frames < 30 fps |
|---|---|---|---|
| Linux EEVDF | 96.2 | 46.4 | 0.0 % |
| ours, fixed 3 ms | 67.3 | 10.5 | 6.3 % |
| ours, agent only (dry run) | 67.8 | 16.4 | 6.0 % |
| ours, BurstNet (all) | **2.5** | 0.3 | 90 % |
| ours, BurstNet (aquarium only) | 22.3 (9.3 / 7.3 / 50.1) | 2.3 | 47 % |

**Meaning:** our scheduler without predictions is 30 % below EEVDF. Using
predictions as slice lengths starves the system (the agent itself dropped
from ~50 to 1–6 refreshes/s, so its tables went stale). The more accurate
aquarium model is 9× better but still far below fixed slices.

## 4. BurstNet setting the deadline only (`-p table_dl`, 8 Dec, sitting F)

The same predictions set only the deadline (vruntime + prediction); every slice
stays 3 ms (the idea of scx_rustland's AI branch).
`sudo ./run_scheds.sh --aquarium 3 burst_table_dl burst_table_dl_only_aquarium`

| Configuration | FPS | 1 % low FPS | frames < 30 fps |
|---|---|---|---|
| BurstNet deadline only (all) | 61.6 (62.8 / 58.2 / 63.7) | 12.3 | 9.7 % |
| BurstNet deadline only (aquarium) | 61.9 (61.9 / 58.9 / 65.0) | 11.6 | 9.2 % |

**Meaning:** no more starvation (2.5 → 61.6 fps), but 9 % below the dry run of
sitting E (67.8). Average request: ~450 µs at wakeups, ~7 ms at requeues, so
busy browser threads are pushed back like the CPU hogs. Model accuracy again
makes no difference.

## 5. BurstNet on Linux's own EEVDF (8 Dec, sittings G and H)

No sched_ext scheduler. `scheds/burst_eevdf/bin/burst_trace` (tracepoints only)
records the task states; `agent.py --eevdf` sets each task's EEVDF request with
`sched_setattr(sched_runtime)` (250 µs–12 ms). The dry run computes everything
but sets nothing.

Aquarium, sitting G:
`sudo ./run_scheds.sh --aquarium 3 eevdf eevdf_burstnet_dry eevdf_burstnet eevdf_burstnet_only_aquarium`

| Configuration | FPS | 1 % low FPS | frames < 30 fps |
|---|---|---|---|
| Linux EEVDF | 96.0 (96.4 / 95.8 / 95.9) | 45.8 | 0.03 % |
| EEVDF + agent only (dry run) | 90.4 (92.8 / 87.8 / 90.6) | 42.6 | 0.05 % |
| EEVDF + BurstNet (all) | 88.8 (90.2 / 88.6 / 87.5) | 42.3 | 0.11 % |
| EEVDF + BurstNet (aquarium) | 88.9 (89.9 / 89.6 / 87.1) | 40.9 | 0.11 % |

Standard benchmarks, sitting H:
`sudo ./run_scheds.sh 3 eevdf eevdf_burstnet burst_table_dl` and later
`sudo ./run_scheds.sh 3 eevdf_burstnet_dry`

| | EEVDF | EEVDF + agent only | EEVDF + BurstNet |
|---|---|---|---|
| schbench request p99 | 36.6 ms | 60.5 | 55.9 |
| schbench request p99.9 | 66.8 ms | 103.3 | 98.9 |
| schbench wakeup p99 | 2,895 µs | 4,284 | 3,783 |
| schbench requests/s | 595 | 577 | 551 |
| mixed wakeup p99 | 270 µs | 1,758 | 751 |
| mixed request p99 | 13.3 ms | 21.3 | 19.2 |
| mixed requests/s | 411 | 380 | 378 |
| cpu throughput | 5,998 ops/s | 5,707 | 5,595 |
| matrix throughput | 12,226 ops/s | 12,267 | 11,660 |
| preemptions/s (tracer) | – | ~2,600 | ~3,700 |

**Meaning:** running the agent and tracer costs most of the loss, even when they
change nothing (schbench p99 +65 %, aquarium −6 % fps). On top of that cost the
predictions improve latency (mixed wakeup p99 −57 %, schbench p99 −8 %) and
reduce throughput (−2 to −5 %, more preemptions). Overall still worse than plain
EEVDF. The dry run ran ~35 min after the others. Why an agent using ~10 % of
one CPU costs this much is not established.

## Overall

BurstNet's predictions are accurate offline, but in four online designs
(slice, deadline only, single workload, EEVDF request) they never beat the
matching configuration without predictions. Setting slices from predictions
is dangerous (starvation); ordering-only is safe but not better; on EEVDF the
predictions do shift latency the right way, but the userspace agent costs more
than they gain. Next: run the network inside the kernel (BPF), removing the
agent's cost.
