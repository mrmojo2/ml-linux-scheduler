#!/usr/bin/env python3
"""Analyse data/pairs.csv (from measure_pairs.py).

Prints:
  1. the slowdown matrix: how much row stressor slows down next to column one
  2. round-to-round agreement (is the measurement repeatable?)
  3. the headroom: for 8-job mixes on 4 SMT cores, the combined throughput
     of the best, average (random) and worst pairing. If best ~ random, there
     is nothing for a pairing scheduler to win.
  4. how much of that headroom simple hand rules get (pair the stressor with
     the most cache misses per instruction with the one with the fewest, etc.,
     from solo counters): what a learned model has to beat.
"""
import argparse
import itertools
import random
import statistics as st
from collections import defaultdict
from pathlib import Path
import csv

HERE = Path(__file__).resolve().parent


def load(path, metric):
    solo, pair = defaultdict(list), defaultdict(list)
    for r in csv.DictReader(open(path)):
        # ipc: instructions per cycle of the thread (stable for every stressor);
        # ops: stress-ng bogo ops/s (not a fixed unit of work for vm, zlib, qsort)
        ops = float(r["ops_per_s"]) if metric == "ops" else float(r["instructions"]) / float(r["cycles"])
        if r["mode"] == "solo":
            solo[r["stressor"]].append((int(r["round"]), ops))
        else:
            pair[(r["stressor"], r["partner"])].append((int(r["round"]), ops))
    return solo, pair


def solo_features(path):
    """Mean solo counters per stressor: LLC misses/instr, L1 misses/instr, IPC."""
    f = defaultdict(list)
    for r in csv.DictReader(open(path)):
        if r["mode"] == "solo":
            i = float(r["instructions"])
            f[r["stressor"]].append((float(r["cache_misses"]) / i,
                                     float(r["L1_dcache_load_misses"]) / i,
                                     i / float(r["cycles"])))
    return {k: [st.mean(x) for x in zip(*v)] for k, v in f.items()}


def perfect_matchings(items):
    if not items:
        yield []
        return
    a = items[0]
    for i in range(1, len(items)):
        rest = items[1:i] + items[i + 1:]
        for m in perfect_matchings(rest):
            yield [(a, items[i])] + m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", type=Path, default=HERE / "data" / "pairs.csv")
    ap.add_argument("--mixes", type=int, default=2000)
    ap.add_argument("--metric", choices=["ipc", "ops"], default="ipc")
    a = ap.parse_args()
    solo, pair = load(a.csv, a.metric)
    print(f"metric: {a.metric}\n")
    names = sorted(solo)
    base = {s: st.mean(v for _, v in solo[s]) for s in names}
    # relative speed of s next to p (1.0 = as fast as alone)
    rel = {k: st.mean(v for _, v in vs) / base[k[0]] for k, vs in pair.items()}

    print("1. speed next to partner, % of solo (row = measured stressor)")
    print(f"{'':9}" + "".join(f"{p[:7]:>8}" for p in names))
    for s in names:
        print(f"{s[:9]:9}" + "".join(f"{100 * rel.get((s, p), float('nan')):8.0f}" for p in names))
    sl = sorted(rel.values())
    print(f"   range {100 * sl[0]:.0f}% .. {100 * sl[-1]:.0f}%, median {100 * st.median(sl):.0f}%")

    print("\n2. repeatability (two rounds)")
    for s in names:
        v = [x for _, x in solo[s]]
        if len(v) > 1:
            print(f"   solo {s:8} spread {100 * (max(v) - min(v)) / st.mean(v):5.1f}%")
    d = []
    for k, vs in pair.items():
        r = defaultdict(list)
        for rd, x in vs:
            r[rd].append(x)
        if len(r) > 1:
            m = [st.mean(x) for x in r.values()]
            d.append(abs(m[0] - m[1]) / st.mean(m))
    if d:
        print(f"   pairs: median round-to-round difference {100 * st.median(d):.1f}%, "
              f"90th pct {100 * sorted(d)[int(0.9 * len(d))]:.1f}%")

    print("\n3. headroom: 8 jobs on 4 cores (sum of per-job speeds, 8.0 = no slowdown)")
    feat = solo_features(a.csv)
    rules = {"LLC misses/instr": 0, "L1 misses/instr": 1, "IPC": 2}
    matchings = list(perfect_matchings(list(range(8))))
    rng = random.Random(0)
    gains_vs_rand, gains_vs_worst = [], []
    rule_gain = defaultdict(list)
    for _ in range(a.mixes):
        mix = [rng.choice(names) for _ in range(8)]
        total = lambda m: sum(rel[(mix[i], mix[j])] + rel[(mix[j], mix[i])] for i, j in m)
        totals = [total(m) for m in matchings]
        best, mean, worst = max(totals), st.mean(totals), min(totals)
        gains_vs_rand.append(best / mean - 1)
        gains_vs_worst.append(best / worst - 1)
        for rname, k in rules.items():
            idx = sorted(range(8), key=lambda i: feat[mix[i]][k])
            rule_gain[rname].append(total([(idx[n], idx[7 - n]) for n in range(4)]) / mean - 1)
    g = sorted(gains_vs_rand)
    print(f"   best pairing vs random pairing: median +{100 * st.median(g):.1f}%, "
          f"90th pct +{100 * g[int(0.9 * len(g))]:.1f}%, max +{100 * g[-1]:.1f}%")
    g = sorted(gains_vs_worst)
    print(f"   best pairing vs worst pairing:  median +{100 * st.median(g):.1f}%, "
          f"max +{100 * g[-1]:.1f}%")

    print("\n4. vs random pairing, mean over the same mixes")
    print(f"   {'best (oracle)':28} {100 * st.mean(gains_vs_rand):+5.1f}%")
    for rname, g in rule_gain.items():
        print(f"   {'rule: highest+lowest ' + rname:28} {100 * st.mean(g):+5.1f}%")
    print("\n   solo profile:  LLC-miss/kI  L1-miss/kI   IPC")
    for s in sorted(names, key=lambda s: feat[s][0]):
        print(f"   {s:12} {1000 * feat[s][0]:11.2f} {1000 * feat[s][1]:11.1f} {feat[s][2]:6.2f}")


if __name__ == "__main__":
    main()
