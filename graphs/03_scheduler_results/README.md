# 03_scheduler_results: figures 9–17 (after the scheduler was built)

Benchmark results of every configuration of the burst scheduler against
Linux's EEVDF: 4 benchmarks (cpu, matrix, schbench, mixed), 3 runs of 30 s
each, plus the BurstNet agent's own log. Every number comes from
`benchmark/results/<configuration>/` (written by `benchmark/run_scheds.sh`);
nothing is simulated or adjusted.

The explanation of every figure for non-specialists, with suggested captions,
is `../04_documents/scheduler_results_guide.pdf`.

## Regenerate

```sh
python3 graphs/03_scheduler_results/export_results.py     # benchmark/results -> data/*.csv
cd graphs/03_scheduler_results && octave --no-gui make_all.m
```

## The figures

| File | Shows |
|---|---|
| `fig09_prediction_vs_scheduling` | the result in one picture: better prediction (left) did not give better scheduling (right) |
| `fig10_latency_results` | schbench and mixed: tail latency and requests/s for every configuration |
| `fig11_throughput` | cpu and matrix: work per second relative to EEVDF (all at parity) |
| `fig12_overhead_vs_prediction` | fixed → agent only → BurstNet: the agent's cost against the predictions' effect |
| `fig13_latency_percentiles` | p50 to p99.9: differences are in the tail, not the typical case |
| `fig14_capping` | uncapped vs capped at 3 ms, for the rule and BurstNet |
| `fig15_context_switches` | the predicted slices really were longer (fewer switches) |
| `fig16_v1_vs_v2` | one shared queue (v1) vs one queue per CPU (v2) |
| `fig17_agent_timeline` | the agent's refresh time, CPU use and work over the benchmark session |

Suggested order in the report: 9, 16, 11, 10, 13, 15, 12, 14, 17. With room
for only three: 9, 10, 12.

## Files

| File | Purpose |
|---|---|
| `export_results.py` | collects `benchmark/results` into `data/` (standard-library Python) |
| `data/configs.csv` | configuration id, internal name, plain label, colour family |
| `data/{cpu,matrix,schbench,mixed}.csv` | one row per run; latencies in µs |
| `data/agent_*.csv`, `data/phases_*.csv` | agent log lines (every 5 s) and when each benchmark ran |
| `sr_*.m` | helpers for these figures: data loading, bar rows, axes, titles |
| `make_all.m` | draws every `fig*.m` |

Caveat: the configurations were benchmarked in three sittings on 2026-12-06
(about 13:15–14:40, 17:35–17:50 and 18:40); comparisons within one sitting are
the most reliable. See the guide, figures 12 and 15.
