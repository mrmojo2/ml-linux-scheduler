#!/usr/bin/env python3
"""Analyse data/mixes.csv (from measure_mixes.py): total speed of each
placement relative to unpinned EEVDF, per mix and overall, plus the clock
frequency of each run (to see whether thermal throttling differs)."""
import argparse
import csv
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONDS = ["eevdf", "best", "rule", "random", "worst"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", type=Path, default=HERE / "data" / "mixes.csv")
    a = ap.parse_args()
    meta = json.loads(a.csv.with_suffix(".json").read_text())
    score, ghz = defaultdict(float), defaultdict(list)
    for r in csv.DictReader(open(a.csv)):
        k = (int(r["mix"]), r["condition"], int(r["rep"]))
        score[k] += float(r["speed"])
        ghz[k].append(float(r["cycles"]) / (float(r["task_clock_ms"]) * 1e6))
    mixes = sorted({m for m, _, _ in score})

    print("total speed (sum of 8 jobs, each relative to running alone), mean of reps;")
    print("in brackets: change vs EEVDF.  pred = predicted from pairs.csv (IPC)\n")
    rel = defaultdict(list)
    for m in mixes:
        mix = meta["mixes"][m]
        print(f"mix {m}: {' '.join(mix['mix'])}")
        e = st.mean(v for (mm, c, _), v in score.items() if mm == m and c == "eevdf")
        for c in CONDS:
            v = [x for (mm, cc, _), x in score.items() if mm == m and cc == c]
            if not v:
                continue
            g = st.mean(x for (mm, cc, _), xs in ghz.items() if mm == m and cc == c for x in xs)
            pred = mix["predicted"].get(c)
            rel[c].append(st.mean(v) / e - 1)
            print(f"  {c:7} {st.mean(v):6.3f} [{min(v):.3f}-{max(v):.3f}] {100 * (st.mean(v) / e - 1):+6.1f}%"
                  f"  {g:.2f} GHz" + (f"  pred {pred:.3f}" if pred else ""))
        print()
    print("mean change vs EEVDF over all mixes:")
    for c in CONDS[1:]:
        if rel[c]:
            print(f"  {c:7} {100 * st.mean(rel[c]):+5.1f}%  (per mix: "
                  + ", ".join(f"{100 * x:+.1f}" for x in rel[c]) + ")")


if __name__ == "__main__":
    main()
