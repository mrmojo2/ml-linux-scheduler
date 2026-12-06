#!/usr/bin/env python3
"""Export the prediction-table layout the userspace agent needs.

Usage:
    python export_table_spec.py data/enqueues.csv [--model models/run1]

Writes MODEL/table_spec.json for design E of sim_table.py (the one the BPF
scheduler implements, see scheds/burst/burst_table.h):

  nreq_base   typical floor(log2(1 + requeue count)) per elapsed bucket; BPF
              turns a requeue count into an offset from it
  cells       one row per table entry, in BPF order (70 wakeup entries, then
              325 requeue entries): the value of every feature the cell
              stands for, i.e. the median of the training enqueues that fall
              into it (falling back to the first dimension's median, then the
              global one, as in the simulation)

The agent then needs no training data, pandas or torch at run time.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from sim_table import DESIGNS, NR_BINS, Table, load
from train import split
from common import load_model

DESIGN = DESIGNS[4]          # "E: D with W=2", must match burst_table.h
CELL_FEATS = ["is_requeue", "log2_elapsed", "log2_n_requeue", "log2_nr_running",
              "log2_sleep", "has_sleep"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--model", type=Path, default=Path("models/run1"))
    args = ap.parse_args()

    _, meta = load_model(args.model)
    print(f"loading {args.dataset} ...", file=sys.stderr)
    df = load(args.dataset)
    part = split(df, meta["args"].get("holdout_label") or [])
    tr = df.iloc[np.flatnonzero(part == "train")]
    t = Table(DESIGN, tr)
    nb = len(t.base)
    nr = DESIGN.nreq_r

    # every wakeup cell: c0 = sleep bucket (-1 = no previous sleep), c1 = runqueue bin
    wc = pd.DataFrame([(s, n) for s in range(-1, nb) for n in range(NR_BINS)],
                      columns=["c0", "c1"])
    # every requeue cell: c0 = elapsed bucket, c1 = count offset, c2 = runqueue bin
    rc = pd.DataFrame([(e, o, n) for e in range(nb) for o in range(-nr, nr + 1)
                       for n in range(NR_BINS)], columns=["c0", "c1", "c2"])
    w = Table._lookup(wc, t.wake_rep, t.wake_feats)
    r = Table._lookup(rc, t.req_rep, t.req_feats)

    cells = []
    for i in range(len(wc)):
        has_sleep = int(wc.c0[i] >= 0)
        cells.append({"is_requeue": 0, "log2_elapsed": 0.0, "log2_n_requeue": 0.0,
                      "log2_nr_running": float(w.log2_nr_running[i]),
                      "log2_sleep": float(w.log2_sleep[i]) if has_sleep else 0.0,
                      "has_sleep": has_sleep})
    for i in range(len(rc)):
        # sleep / has_sleep of a requeue come from the task's current burst
        cells.append({"is_requeue": 1, "log2_elapsed": float(r.log2_elapsed[i]),
                      "log2_n_requeue": float(r.log2_n_requeue[i]),
                      "log2_nr_running": float(r.log2_nr_running[i]),
                      "log2_sleep": None, "has_sleep": None})

    spec = {
        "design": DESIGN.name,
        "n_wake": len(wc), "n_req": len(rc),
        "nreq_base": [int(b) for b in t.base],
        "cell_features": CELL_FEATS,
        "cells": [[c[f] for f in CELL_FEATS] for c in cells],
        "train_enqueues": len(tr),
    }
    assert spec["n_wake"] == 70 and spec["n_req"] == 325, "layout differs from burst_table.h"
    out = args.model / "table_spec.json"
    out.write_text(json.dumps(spec))
    print(f"wrote {out}: {len(cells)} cells, nreq_base {spec['nreq_base']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
