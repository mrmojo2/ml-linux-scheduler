#!/usr/bin/env python3
"""Collect the scheduler benchmark results into plot-ready CSV files.

    python3 graphs/03_scheduler_results/export_results.py [--results benchmark/results]

Reads benchmark/results/<configuration>/{cpu,matrix,schbench,mixed}.csv (one
row per run, written by benchmark/benchmark.py) and the BurstNet agent logs
(agent.log, one stats line every 5 s), and writes to data/ next to this file:

  configs.csv          id, internal name, plain label, family
  cpu.csv, matrix.csv  config id, run, context switches, migrations, ops/s
  schbench.csv,        config id, run, wakeup p50/p90/p99/p99.9 (µs),
  mixed.csv            request p50/p90/p99/p99.9 (µs), requests/s
  agent_<cfg>.csv      t (s since agent start), tasks, refreshes/s, tables
                       written/s, refresh avg/max (ms), overruns, agent CPU %
  phases_<cfg>.csv     benchmark id (1 cpu, 2 matrix, 3 schbench, 4 mixed),
                       run, start and end time (s since agent start)

Only standard-library Python; nothing is computed except unit-free copying,
so every plotted number can be traced to a file in benchmark/results.
"""
import argparse
import csv
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# id, internal name, plain label (no commas: Octave reads it as plain CSV), family
# families: 1 Linux, 2 ours fixed, 3 "ran long" rule, 4 BurstNet, 5 agent only, 6 first version
CONFIGS = [
    # results/eevdf was re-measured on 2026-12-08; figures 9-17 use the 6 Dec run
    (1, "eevdf_2026-12-06", "Linux EEVDF", 1),
    (2, "burst_fixed", "fixed 3 ms", 2),
    (3, "burst_mlfq", "'ran long' rule", 3),
    (4, "burst_mlfq_cap3", "'ran long' rule (capped)", 3),
    (5, "burst_table", "BurstNet", 4),
    (6, "burst_table_cap3", "BurstNet (capped)", 4),
    (7, "burst_table_dry", "agent only (dry run)", 5),
    (8, "v1_global_queue_burst_fixed", "v1: one shared queue", 6),
    (9, "v1_global_queue_burst_mlfq", "v1: one shared queue (rule)", 6),
    # BurstNet trained on one workload only (2026-12-08 sitting)
    (10, "burst_table_only_cpu-saturated", "BurstNet (cpu-saturated only)", 4),
    (11, "burst_table_only_schbench", "BurstNet (schbench only)", 4),
    # 2026-12-08 evening sitting (compare only with each other)
    (12, "eevdf_2026-12-08", "Linux EEVDF (8 Dec)", 1),
    (13, "eevdf_burstnet_dry", "EEVDF + agent only (dry run)", 5),
    (14, "eevdf_burstnet", "EEVDF + BurstNet requests", 4),
    (15, "burst_table_dl", "BurstNet deadline only", 4),
    # 2026-12-09 sitting: BurstNet inside the kernel (scheds/burstnet_kmod)
    (16, "eevdf_2026-12-09a", "Linux EEVDF (9 Dec)", 1),
    (17, "eevdf_kmod_dry_2026-12-09a", "EEVDF + kernel module (dry run)", 5),
    (18, "eevdf_kmod", "EEVDF + in-kernel BurstNet", 4),
    # 2026-12-09 second sitting: requests capped at 2.8 ms
    (19, "eevdf_2026-12-09b", "Linux EEVDF (9 Dec, 2nd)", 1),
    (20, "eevdf_kmod_dry", "EEVDF + kernel module (dry run, 2nd)", 5),
    (21, "eevdf_kmod_cap_2026-12-09b", "EEVDF + in-kernel BurstNet (capped)", 4),
    # 2026-12-09 third sitting: single-workload models in the kernel (capped)
    (22, "eevdf", "Linux EEVDF (9 Dec, 3rd)", 1),
    (23, "eevdf_kmod_cap", "in-kernel BurstNet capped, general model", 4),
    (24, "eevdf_kmod_cap_only_cpu-oversub", "in-kernel capped, only cpu-oversub", 5),
    (25, "eevdf_kmod_cap_only_matrix", "in-kernel capped, only matrix", 5),
    (26, "eevdf_kmod_cap_only_schbench", "in-kernel capped, only schbench", 5),
    (27, "eevdf_kmod_cap_only_mixed", "in-kernel capped, only mixed", 5),
]
BENCH = {"cpu": 1, "matrix": 2, "schbench": 3, "mixed": 4}
RUN_S = 30  # each benchmark run lasts 30 s (benchmark.py)
COLS = {
    "cpu": ["context_switches", "cpu_migrations", "bogo_ops_per_s"],
    "matrix": ["context_switches", "cpu_migrations", "bogo_ops_per_s"],
    "schbench": ["wakeup_p50", "wakeup_p90", "wakeup_p99", "wakeup_p999",
                 "request_p50", "request_p90", "request_p99", "request_p999", "average_rps"],
}
COLS["mixed"] = COLS["schbench"]
AGENT_RE = re.compile(
    r"tasks\s+(\d+)\s+refreshes/s\s+(\d+)\s+tables written/s\s+(\d+).*?"
    r"refresh time avg\s+([\d.]+) ms max\s+([\d.]+) ms\s+overruns (\d+)\s+agent CPU\s+([\d.]+)%")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=ROOT / "benchmark" / "results")
    ap.add_argument("--out", type=Path, default=HERE / "data")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    with open(args.out / "configs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "label", "family"])
        w.writerows(CONFIGS)

    for bench, cols in COLS.items():
        rows = []
        for cid, name, _, _ in CONFIGS:
            p = args.results / name / f"{bench}.csv"
            if not p.exists():
                print(f"  missing {p}")
                continue
            for r in csv.DictReader(open(p)):
                rows.append([cid, r["run"]] + [r[c] for c in cols])
        with open(args.out / f"{bench}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["config", "run"] + cols)
            w.writerows(rows)
        print(f"wrote data/{bench}.csv ({len(rows)} runs)")

    for cid, name, _, _ in CONFIGS:
        log = args.results / name / "agent.log"
        if not log.exists():
            continue
        lines = [m.groups() for m in map(AGENT_RE.search, open(log)) if m]
        period = 5.0                                   # run_scheds.sh starts the agent with -i 5
        with open(args.out / f"agent_{name}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t_s", "tasks", "refreshes_per_s", "tables_per_s",
                        "refresh_avg_ms", "refresh_max_ms", "overruns", "agent_cpu_pct"])
            for i, g in enumerate(lines):
                w.writerow([period * (i + 1), *g])
        # The log has no timestamps: it ends when the last run ends, and has one
        # line per 5 s, so the agent started about len(lines) * 5 s before that.
        # Each run's CSV timestamp is written when the run ends.
        runs = []
        for bench, bid in BENCH.items():
            for r in csv.DictReader(open(args.results / name / f"{bench}.csv")):
                runs.append((bid, int(r["run"]), datetime.fromisoformat(r["timestamp"])))
        t_end = max(t for _, _, t in runs)
        t0 = t_end.timestamp() - period * len(lines)
        with open(args.out / f"phases_{name}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["bench", "run", "t_start", "t_end"])
            for bid, run, t in sorted(runs, key=lambda x: x[2]):
                e = t.timestamp() - t0
                w.writerow([bid, run, round(e - RUN_S, 1), round(e, 1)])
        print(f"wrote data/agent_{name}.csv ({len(lines)} lines) and phases_{name}.csv")


if __name__ == "__main__":
    main()
