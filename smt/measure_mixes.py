#!/usr/bin/env python3
"""EEVDF baseline: 8 single-threaded jobs on the 8 hyperthreads (4 cores).

For each job mix, run the same 8 stress-ng jobs:
  eevdf    unpinned, Linux places them (the baseline)
  best     pinned in the pairing with the highest predicted total speed
  rule     pinned by the best hand rule (highest + lowest L1 misses/instr)
  random   pinned in a random pairing
  worst    pinned in the pairing with the lowest predicted total speed
Predictions come from the measured pairs (data/pairs.csv, IPC metric).

Speed of a job = instructions per second / its solo instructions per second;
the score of a run is the sum over the 8 jobs. Conditions of a mix run in
random order, repeated, so thermal drift spreads over all of them.

  python3 measure_mixes.py            # 6 mixes x 5 conditions x 2 reps, ~28 min
"""
import argparse
import csv
import json
import random
import statistics as st
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from analyse_pairs import load, perfect_matchings, solo_features

HERE = Path(__file__).resolve().parent
# (migrations and context switches cannot be counted without root: perf
# restricts them to user mode, where they are always 0)
EVENTS = ["instructions:u", "cycles:u", "task-clock"]
CONDITIONS = ["eevdf", "best", "rule", "random", "worst"]
FIXED_MIXES = [
    ["stream", "vm", "memcpy", "cache", "matrix", "l1cache", "zlib", "hash"],
    ["stream", "stream", "vm", "vm", "matrix", "matrix", "l1cache", "l1cache"],
]


def core_pairs():
    sib = set()
    for d in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/topology/thread_siblings_list"):
        sib.add(tuple(sorted(int(x) for x in d.read_text().strip().replace("-", ",").split(","))))
    return sorted(sib)


def plan(mix, rel, feat, rng):
    """Matchings (list of index pairs) for each pinned condition."""
    total = lambda m: sum(rel[(mix[i], mix[j])] + rel[(mix[j], mix[i])] for i, j in m)
    ms = sorted(perfect_matchings(list(range(8))), key=total)
    idx = sorted(range(8), key=lambda i: feat[mix[i]][1])
    return {"best": ms[-1], "worst": ms[0], "random": rng.choice(ms),
            "rule": [(idx[n], idx[7 - n]) for n in range(4)]}, total


def run(mix, cpus, duration, tmp):
    procs = []
    for i, s in enumerate(mix):
        out = tmp / f"{i}.perf"
        cmd = ["perf", "stat", "-x,", "-o", str(out), "-e", ",".join(EVENTS), "--",
               "stress-ng", f"--{s}", "1", "--timeout", f"{duration}s", "-q"]
        if cpus[i] is not None:
            cmd[cmd.index("-q"):cmd.index("-q")] = ["--taskset", str(cpus[i])]
        procs.append((subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE), out))
    res = []
    for p, out in procs:
        _, err = p.communicate()
        if p.returncode:
            raise RuntimeError(err.decode()[-300:])
        v = {}
        for line in out.read_text().splitlines():
            f = line.split(",")
            if len(f) > 3:   # perf adds ":u" to software events: task-clock:u
                v[f[2].removesuffix(":u") if f[2] not in EVENTS else f[2]] = float(f[0])
        res.append(v)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pairs", type=Path, default=HERE / "data" / "pairs.csv")
    ap.add_argument("--random-mixes", type=int, default=4)
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--duration", type=float, default=20)
    ap.add_argument("--gap", type=float, default=5)
    ap.add_argument("--out", type=Path, default=HERE / "data" / "mixes.csv")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    solo, pair = load(a.pairs, "ipc")
    names = sorted(solo)
    base = {s: st.mean(v for _, v in solo[s]) for s in names}
    rel = {k: st.mean(v for _, v in vs) / base[k[0]] for k, vs in pair.items()}
    feat = solo_features(a.pairs)
    # solo speed for normalising: instructions per second alone
    solo_ips = {}
    for r in csv.DictReader(open(a.pairs)):
        if r["mode"] == "solo":
            solo_ips.setdefault(r["stressor"], []).append(float(r["instructions"]) / float(r["duration_s"]))
    solo_ips = {k: st.mean(v) for k, v in solo_ips.items()}

    rng = random.Random(a.seed)
    mixes = FIXED_MIXES + [sorted(rng.choice(names) for _ in range(8)) for _ in range(a.random_mixes)]
    cores = core_pairs()
    plans, jobs = [], []
    for mi, mix in enumerate(mixes):
        p, total = plan(mix, rel, feat, rng)
        plans.append({"mix": mix, **{c: p[c] for c in p},
                      "predicted": {c: round(total(p[c]), 4) for c in p}})
        for rep in range(a.reps):
            conds = CONDITIONS[:]
            rng.shuffle(conds)
            jobs += [(rep, mi, c) for c in conds]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    (a.out.with_suffix(".json")).write_text(json.dumps(
        {"core_pairs": cores, "duration_s": a.duration, "mixes": plans}, indent=1))
    print(f"{len(mixes)} mixes, {len(jobs)} runs, ~{len(jobs) * (a.duration + a.gap + 1) / 60:.0f} min -> {a.out}", flush=True)

    new = not a.out.exists()
    with open(a.out, "a", newline="") as fh, tempfile.TemporaryDirectory() as td:
        w = csv.writer(fh)
        if new:
            w.writerow(["rep", "seq", "time", "mix", "condition", "job", "stressor", "cpu", "duration_s",
                        "instructions", "cycles", "task_clock_ms",
                        "speed"])
        for seq, (rep, mi, cond) in enumerate(jobs):
            mix = mixes[mi]
            cpus = [None] * 8
            if cond != "eevdf":
                for (i, j), core in zip(plans[mi][cond], cores):
                    cpus[i], cpus[j] = core
            now = datetime.now().isoformat(timespec="seconds")
            res = run(mix, cpus, a.duration, Path(td))
            score = 0
            for i, (s, v) in enumerate(zip(mix, res)):
                speed = v["instructions:u"] / a.duration / solo_ips[s]
                score += speed
                w.writerow([rep, seq, now, mi, cond, i, s, "" if cpus[i] is None else cpus[i], a.duration,
                            v["instructions:u"], v["cycles:u"], v["task-clock"], round(speed, 5)])
            fh.flush()
            print(f"[{seq + 1}/{len(jobs)}] mix {mi} {cond:6} score {score:.3f}", flush=True)
            time.sleep(a.gap)


if __name__ == "__main__":
    main()
