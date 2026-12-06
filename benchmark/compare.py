#!/usr/bin/env python3
"""Side-by-side table of benchmark results (mean ± std over runs).

Usage:
    python compare.py [CONFIG ...]      # default: every directory in results/

Each CONFIG is a directory under results/ written by benchmark.py
(e.g. eevdf burst_fixed burst_mlfq). Cache counters are omitted; they are
dominated by the workload, not the scheduler.
"""
from __future__ import annotations

import csv
import statistics as st
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
BENCHES = ["cpu", "matrix", "schbench", "mixed"]
SKIP = {"run", "timestamp", "cache_misses", "cache_references"}


def load(cfg: str, bench: str) -> list[dict[str, str]]:
    path = RESULTS / cfg / f"{bench}.csv"
    return list(csv.DictReader(path.open())) if path.exists() else []


def main() -> int:
    cfgs = sys.argv[1:] or sorted(p.name for p in RESULTS.iterdir() if p.is_dir())
    width = max(20, *(len(c) + 2 for c in cfgs))
    for bench in BENCHES:
        data = {c: load(c, bench) for c in cfgs}
        rows = next((d for d in data.values() if d), None)
        if rows is None:
            continue
        print(f"\n### {bench}")
        print(f"{'metric':<17}" + "".join(f"{c:>{width}}" for c in cfgs))
        for k in (k for k in rows[0] if k not in SKIP):
            cells = []
            for c in cfgs:
                v = [float(r[k]) for r in data[c] if r.get(k)]
                if not v:
                    cells.append(f"{'-':>{width}}")
                    continue
                sd = st.stdev(v) if len(v) > 1 else 0.0
                cells.append(f"{f'{st.mean(v):,.0f} ±{sd:,.0f}':>{width}}")
            print(f"{k:<17}" + "".join(cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
