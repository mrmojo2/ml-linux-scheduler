#!/usr/bin/env python3
"""Measure how much single-threaded programs slow each other down when they
share one physical core (two SMT siblings), and record their hardware counters.

Every stressor runs alone on one hyperthread (sibling idle), and every pair
(including a stressor with itself) runs on the two siblings of one core at the
same time. slowdown = 1 - (ops/s next to partner) / (ops/s alone).

No root needed: counters are user-space only (:u), perf_event_paranoid <= 2.
Keep the machine otherwise idle while it runs.

  python3 measure_pairs.py                    # 12 stressors, 6 s, 2 rounds
  python3 measure_pairs.py --duration 3 --rounds 1 --stressors cpu,stream  # quick
"""
import argparse
import csv
import itertools
import random
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
STRESSORS = ["cpu", "matrix", "stream", "cache", "l1cache", "vm", "branch",
             "qsort", "zlib", "hash", "fp", "memcpy"]
# instructions and cycles use fixed counters; four programmable ones fit
# without multiplexing while SMT is on
EVENTS = ["instructions:u", "cycles:u", "cache-references:u", "cache-misses:u",
          "L1-dcache-load-misses:u", "branch-misses:u"]
COLS = ["round", "seq", "time", "mode", "stressor", "partner", "cpu", "duration_s",
        "ops_per_s", *[e.split(":")[0].replace("-", "_") for e in EVENTS],
        "counter_pct"]


def siblings():
    """Pick a physical core (not core 0, which takes most interrupts) and
    return its two hyperthreads."""
    cores = {}
    for d in Path("/sys/devices/system/cpu").glob("cpu[0-9]*"):
        f = d / "topology" / "thread_siblings_list"
        if f.exists():
            cpus = sorted(int(x) for x in re.split(r"[,-]", f.read_text().strip()))
            cores[tuple(cpus)] = 1
    pairs = sorted(c for c in cores if len(c) == 2)
    if not pairs:
        sys.exit("no SMT sibling pairs found (SMT off?)")
    return pairs[-1]


def start(stressor, cpu, duration, tmp, tag):
    yaml = tmp / f"{tag}.yaml"
    perf = tmp / f"{tag}.perf"
    cmd = ["perf", "stat", "-x,", "-o", str(perf), "-e", ",".join(EVENTS), "--",
           "stress-ng", f"--{stressor}", "1", "--taskset", str(cpu),
           "--timeout", f"{duration}s", "--metrics", "-Y", str(yaml), "-q"]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE), yaml, perf


def collect(proc, yaml, perf, stressor):
    _, err = proc.communicate()
    if proc.returncode:
        raise RuntimeError(f"{stressor}: exit {proc.returncode}: {err.decode()[-300:]}")
    y = yaml.read_text()
    m = re.search(rf"stressor: {re.escape(stressor)}\b.*?bogo-ops-per-second-real-time: ([0-9.]+)", y, re.S)
    if not m:
        raise RuntimeError(f"{stressor}: no ops/s in metrics")
    vals, pct = {}, []
    for line in perf.read_text().splitlines():
        f = line.split(",")
        if len(f) > 4 and f[2] in EVENTS:
            vals[f[2]] = float(f[0]) if f[0] not in ("<not counted>", "<not supported>") else float("nan")
            pct.append(float(f[4] or 0))
    return float(m.group(1)), [vals.get(e, float("nan")) for e in EVENTS], min(pct or [0])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stressors", default=",".join(STRESSORS))
    ap.add_argument("--duration", type=float, default=6)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--gap", type=float, default=1.0, help="idle seconds between runs (cooling)")
    ap.add_argument("--out", type=Path, default=HERE / "data" / "pairs.csv")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    names = a.stressors.split(",")
    c0, c1 = siblings()
    jobs = []
    for r in range(a.rounds):
        js = [("solo", s, None) for s in names] + \
             [("pair", x, y) for x, y in itertools.combinations_with_replacement(names, 2)]
        random.Random(a.seed + r).shuffle(js)   # spread thermal drift over all cases
        jobs += [(r, *j) for j in js]
    total = len(jobs) * (a.duration + a.gap + 0.5)
    print(f"cores {c0}+{c1} (siblings), {len(names)} stressors, {len(jobs)} runs, "
          f"~{total / 60:.0f} min -> {a.out}", flush=True)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    new = not a.out.exists()
    with open(a.out, "a", newline="") as fh, tempfile.TemporaryDirectory() as td:
        w = csv.writer(fh)
        if new:
            w.writerow(COLS)
        tmp = Path(td)
        for seq, (rnd, mode, x, y) in enumerate(jobs):
            now = datetime.now().isoformat(timespec="seconds")
            sides = [(x, y, c0)] if mode == "solo" else [(x, y, c0), (y, x, c1)]
            procs = [(s, p, cpu, *start(s, cpu, a.duration, tmp, f"{seq}_{i}"))
                     for i, (s, p, cpu) in enumerate(sides)]
            for s, p, cpu, proc, yaml, perf in procs:
                ops, ctr, pct = collect(proc, yaml, perf, s)
                w.writerow([rnd, seq, now, mode, s, p or "", cpu, a.duration, ops, *ctr, pct])
            fh.flush()
            print(f"[{seq + 1}/{len(jobs)}] {mode} {x}{'' if y is None else ' + ' + y}", flush=True)
            time.sleep(a.gap)


if __name__ == "__main__":
    main()
