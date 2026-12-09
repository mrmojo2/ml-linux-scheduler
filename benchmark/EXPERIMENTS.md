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
| H | 8 Dec ~20:03–20:46 | standard: eevdf (now `eevdf_2026-12-08`), eevdf_burstnet, burst_table_dl (~20:20), eevdf_burstnet_dry (~20:40) |
| I | 9 Dec 17:37–18:04 | standard + aquarium: eevdf (now `eevdf_2026-12-09a`), eevdf_kmod_dry (now `eevdf_kmod_dry_2026-12-09a`), eevdf_kmod |
| J | 9 Dec 18:12–18:30 | standard: eevdf (now `eevdf_2026-12-09b`), eevdf_kmod_dry, eevdf_kmod_cap (now `eevdf_kmod_cap_2026-12-09b`) |
| K | 9 Dec 18:45–19:23 | standard: eevdf, eevdf_kmod_cap, eevdf_kmod_cap_only_{cpu-oversub, matrix, schbench, mixed} |
| L | 9 Dec 19:27–19:37 | aquarium: eevdf, eevdf_kmod_cap, eevdf_kmod_cap_only_{aquarium, schbench} |

`results/eevdf` and `results/eevdf_kmod_cap` hold sittings K and L;
`results/eevdf_kmod_dry` holds sitting J (its aquarium files: sitting I). Earlier EEVDF runs:
`eevdf_2026-12-06` (A), `eevdf_2026-12-08` (G, H), `eevdf_2026-12-09a` (I).
The `*_2026-12-09a` standard CSVs were overwritten by sitting J before being
committed and were rebuilt from the exported figure data (all measured values
original; timestamps and cache counters lost; see RECOVERED.txt there).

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

## 6. BurstNet inside the kernel (9 Dec, sitting I)

`scheds/burstnet_kmod`: a kernel module. Tracepoint probes keep each task's
burst history; at every wakeup BurstNet (model `run1`, fixed-point integers,
`ml/neural_net/export_kernel_model.py`) predicts the burst and writes it as the
task's EEVDF request (`se.slice`, 250 µs–12 ms). No userspace agent, no BPF
tracer. Integer vs float network: MAE 0.809 vs 0.811 on 150k wakeup rows; the
C code equals the Python mirror exactly (`test_nn.py`). Dry run: predicts,
changes nothing.

`sudo ./run_scheds.sh 3 eevdf eevdf_kmod_dry eevdf_kmod` and
`sudo ./run_scheds.sh --aquarium 3 eevdf eevdf_kmod_dry eevdf_kmod`
(one sitting, 17:37–18:04; mean, [min–max] of 3 runs)

| | EEVDF | EEVDF + module, dry run | EEVDF + module |
|---|---|---|---|
| schbench request p50 | 24.5 ms | 23.2 | 24.2 |
| schbench request p99 | 32.6 ms [32.4–33.1] | 35.6 [31.3–40.3] | **66.8** [65.9–67.7] |
| schbench request p99.9 | 41.8 ms | 59.9 | 102.5 |
| schbench wakeup p99 | 2,820 µs | 3,143 | **13,125** |
| schbench wakeup p99.9 | 3,324 µs | 5,025 | 17,568 |
| schbench requests/s | 619 | 648 | 596 |
| mixed wakeup p99 | 311 µs [213–432] | 269 [208–329] | 686 [635–719] |
| mixed request p99 | 12.1 ms | 11.3 | 14.4 |
| mixed requests/s | 426 | 429 | 432 |
| cpu throughput | 6,087 ops/s | 6,078 | 6,120 |
| cpu context switches | 93k | 90k | 172k |
| matrix throughput | 12,649 ops/s | 12,604 | 12,709 |
| aquarium fps | 96.6 [95.5–97.4] | 96.3 [95.2–98.1] | 93.7 [91.5–95.4] |
| aquarium 1 % low fps | 46.3 | 46.8 | 47.0 |

Module counters (standard benchmarks, ~6 min): 412k predictions in 1.37 s of
CPU (3.3 µs each, ~0.4 % of one CPU); real run: 377k requests set at wakeup,
39k at switch-in; requests set: 74 % under 0.5 ms, 23 % at 6 ms or more.
(schbench wakeup p50 is bimodal between sittings and runs, 7 µs or ~1.8 ms;
not used.)

**Meaning:** in the kernel the cost is gone: the dry run is within noise of
EEVDF on every benchmark (the Python agent cost +65 % schbench p99 and −6 %
fps). With the cost gone, the predictions themselves hurt latency: schbench
wakeup p99 rises to 13.1 ms, just above the largest request allowed (12 ms).
Tasks predicted to run long get long requests, run that long before EEVDF picks
again, and woken tasks wait behind them. Throughput is unchanged or +0.7 %
(cpu). Mapping "predicted burst" directly to "EEVDF request" is the wrong
policy for latency; the default 2.8 ms for everyone is better.

## 7. In-kernel BurstNet with requests capped at 2.8 ms (9 Dec, sitting J)

Same module, `max_us=2800`: a prediction can make a task's request shorter
than EEVDF's default 2.8 ms, never longer.
`sudo ./run_scheds.sh 3 eevdf eevdf_kmod_dry eevdf_kmod_cap` (18:12–18:30).
Last column: the uncapped module of sitting I, for reference.

| | EEVDF | module, dry run | module, capped | (uncapped, sitting I) |
|---|---|---|---|---|
| schbench request p99 | 32.8 ms [32–33] | 38.9 [35–42] | 34.0 [33–36] | 66.8 |
| schbench request p99.9 | 45.2 ms | 65.1 | 51.5 | 102.5 |
| schbench wakeup p99 | 2,820 µs | 3,276 | 2,831 | 13,125 |
| schbench wakeup p99.9 | 3,383 µs | 5,395 | 3,607 | 17,568 |
| schbench requests/s | 619 | 622 | 613 | 596 |
| mixed wakeup p99 | 297 µs [240–357] | 672 [203–1003] | 420 [402–429] | 686 |
| mixed request p99 | 10.9 ms | 15.0 | 15.3 | 14.4 |
| mixed requests/s | 429 | 413 | 420 | 432 |
| cpu throughput | 6,126 ops/s | 5,992 | 5,921 | 6,120 |
| cpu context switches | 92k | 91k | 174k | 172k |
| matrix throughput | 12,727 ops/s | 12,584 | 12,475 | 12,709 |

Requests set by the capped module: 73 % under 0.5 ms, 25 % at the 2.8 ms cap.

**Meaning:** the cap removes the damage (schbench wakeup p99 13.1 ms → 2.8 ms,
request p99 66.8 → 34.0 ms). Against its own dry run the capped predictions
improve every latency measure (schbench p99 −13 %, wakeup p99.9 −33 %, mixed
wakeup p99 −37 %) at a throughput cost (cpu −1.2 %, matrix −0.9 %, twice the
context switches). Against plain EEVDF it is level on schbench and worse on
mixed and throughput. In this sitting the dry run itself cost more than in
sitting I (schbench p99 +19 %, mixed wakeup p99 doubled with a wide spread,
cpu −2.2 %), so the module's cost is small but not always zero.

## 8. In-kernel specialists: trained on one workload, tested on all (9 Dec, sittings K, L)

The capped module (requests ≤ 2.8 ms) with the single-workload models of
section 2 (`models/only_<label>`, trained 8 Dec on the 6 Dec recordings, same
kernel 7.3.5), each built as its own module (`make MODEL=only_<label>`).
`sudo ./run_scheds.sh 3 eevdf eevdf_kmod_cap eevdf_kmod_cap_only_cpu-oversub
eevdf_kmod_cap_only_matrix eevdf_kmod_cap_only_schbench eevdf_kmod_cap_only_mixed`
and `sudo ./run_scheds.sh --aquarium 3 eevdf eevdf_kmod_cap
eevdf_kmod_cap_only_aquarium eevdf_kmod_cap_only_schbench`.
Bold: the specialist on its own workload ("cpu" = cpu-oversub workload).

| | EEVDF | general (run1) | only cpu-oversub | only matrix | only schbench | only mixed |
|---|---|---|---|---|---|---|
| schbench request p99 (ms) | 32.4 | 35.2 | 54.9 | 39.9 | **35.6** | 40.0 |
| schbench wakeup p99 (µs) | 2,820 | 2,841 | 1,303 | 2,820 | **2,895** | 2,815 |
| schbench requests/s | 621 | 618 | 553 | 584 | **601** | 553 |
| mixed wakeup p99 (µs) | 292 [181–454] | 570 | 111 | 64 [62–66] | 546 | **524** |
| mixed wakeup p99.9 (µs) | 1,628 | 2,221 | 419 | 262 | 2,188 | **2,060** |
| mixed request p99 (ms) | 11.8 | 15.6 | 12.5 | 11.2 | 14.6 | **14.6** |
| mixed requests/s | 429 | 418 | 418 | 418 | 413 | **416** |
| cpu ops/s | 6,144 | 6,021 | **5,872** | 5,845 | 5,781 | 5,835 |
| cpu context switches | 91k | 228k | **266k** | 223k | 348k | 184k |
| matrix ops/s | 12,608 | 12,679 | 12,345 | **12,069** | 12,335 | 12,172 |
| requests set < 0.5 ms | – | 71 % | 98 % | 86 % | 69 % | 80 % |

| aquarium (sitting L) | EEVDF | general (run1) | only aquarium | only schbench |
|---|---|---|---|---|
| fps | 97.0 [96.5–97.8] | 94.7 [94.0–95.5] | **93.5** [92.4–94.1] | 92.4 [91.6–93.3] |
| 1 % low fps | 47.0 [46.1–47.8] | 51.6 [50.7–52.3] | **50.4** [48.9–51.3] | 50.3 [46.0–53.8] |
| frame time p99 | 21.3 ms | 19.4 | **19.8** | 20.0 |

**Meaning:**
- No specialist beats the general model on its own workload, and none beats
  EEVDF there: cpu-oversub on cpu −4.4 %, matrix on matrix −4.3 %, schbench on
  schbench level (p99 35.6 vs 35.2 ms general, 32.4 EEVDF), mixed on mixed
  slightly better than general, still worse than EEVDF; aquarium on aquarium
  slightly below general. Training on the target workload does not help.
- The largest latency gains come from the *wrong* models: the cpu-oversub and
  matrix specialists cut mixed wakeup p99 from 292 µs (EEVDF) to 111 and 64 µs
  (p99.9 1,628 → 262 µs), and cpu-oversub halves schbench wakeup p99. These
  models predict short bursts for almost everything (98 % / 86 % of requests
  < 0.5 ms): the gain comes from short requests in general, paid for with
  throughput (schbench −11 %, cpu −5 %, matrix −2 to −4 %), not from accurate
  predictions. Untested control: every task at a fixed 0.5 ms request, no network.
- Aquarium: every capped module lowers average fps (−2.4 to −4.7 %) but
  improves the worst frames (1 % low +7 to +10 %, non-overlapping ranges for
  the general and aquarium models; p99 frame time −6 to −9 %).

## Overall

BurstNet's predictions are accurate offline, but in four online designs
(slice, deadline only, single workload, EEVDF request) they never beat the
matching configuration without predictions. Setting slices from predictions
is dangerous (starvation); ordering-only is safe but not better; on EEVDF the
predictions do shift latency the right way, but the userspace agent costs more
than they gain. Inside the kernel (section 6) the cost disappears, and the
predictions alone still hurt tail latency: long predicted bursts become long
EEVDF requests, and woken tasks wait behind them. Capping requests at the
default (section 7) makes the predictions help latency relative to the dry
run, roughly matching plain EEVDF on schbench, but no configuration beats
plain EEVDF overall. Specialist models (section 8) do no better on their own
workload; the biggest latency gains came from models that simply predict
short bursts everywhere, a latency-for-throughput trade rather than a
benefit of prediction accuracy.
