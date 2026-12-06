#!/usr/bin/env python3
"""Offline simulation of "option B": NN in userspace, prediction tables in BPF.

Usage:
    python sim_table.py data/enqueues.csv --model models/run1
                        [--periods-ms 1 4 16 64 256 1000]
                        [--out ../../graphs/02_prediction_results/data/optionb_sim.csv]

The design being evaluated
--------------------------
A userspace agent wakes every T ms, reads every task's state from BPF maps,
runs BurstNet, and writes a small PREDICTION TABLE per task into a BPF map.
At each enqueue the BPF scheduler only looks up one entry of that table.

The agent cannot know the features that are only decided at the enqueue
itself, but BPF knows them exactly at the enqueue. So the table is INDEXED
by them, and BPF picks the entry:

  * wakeup entries:  by SLEEP length (log2 buckets, + one "no previous
                     sleep"), optionally x RUNQUEUE length
  * requeue entries: by ELAPSED time in the current burst (log2 buckets),
                     optionally x REQUEUE COUNT (offset from the typical count
                     for that elapsed time) x RUNQUEUE length

Every bucket index is cheap in BPF: an integer log2 (fls) and a clamp. Each
table entry is computed by the agent from the median feature values of its
cell in the training data. Several DESIGNS (which dimensions are indexed,
bucket width W in log2 units) are compared; see DESIGNS below.

Everything else comes from the agent's SNAPSHOT of the task, taken at the
last refresh:
  * history (previous bursts, EWMAs, weight, policy): as of the last burst
    that had ENDED by the refresh time
  * wakeup context (waker, is_new, the sleep of the current burst for
    requeues): from the last burst that had STARTED by the refresh time
  * runqueue length, if not indexed: at the task's last enqueue before the
    refresh
  * requeue count, if not indexed: estimated from the elapsed bucket (median
    count for that elapsed time in the training data)
Tasks the agent has never seen (no enqueue before the refresh) use a global
fallback table built from "no history" inputs.

What is measured
----------------
On the test split used by train.py (same split function), the prediction a
table lookup would have given at every enqueue, compared with the true
remaining burst. Variants, from ideal to realistic:
  exact            BurstNet with exact per-enqueue features (the reported model)
  buckets only     exact features, except those the table cell stands for
                   (indexed or estimated) replaced by the cell's value
  table fresh      full table design with a snapshot taken just before each
                   enqueue (T -> 0): bucketing + snapshot approximations
  table (T ms)     the realistic case: refresh every T ms (random phase)
Baselines (EWMA 1/8, MLFQ-style) are repeated for reference.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from common import CAP_NS, FEATURES, TARGET, load_model
from train import baselines, metrics, split

# Features decided at the enqueue itself.
ENQ = ["is_requeue", "log2_elapsed", "log2_n_requeue", "log2_nr_running"]
# Wakeup context of the current burst (fixed for the whole burst).
WAKE = ["log2_sleep", "has_sleep", "is_new", "has_waker", "waker_same_tgid", "waker_idle"]
# Task properties and history of completed bursts.
HIST = [f for f in FEATURES if f not in ENQ + WAKE]

LO = 8.0                 # bucket range in log2(1 + ns): 256 ns ..
HI = 34.0                # .. ~17 s; values outside are clamped to the end buckets
NR_BINS = 5              # runqueue bins: floor(log2(1 + nr)) = 0, 1, 2, 3, 4+
TSHIFT = 40              # composite key: task_id << 40 | ns since capture start


def bucket(v: np.ndarray, width: float) -> np.ndarray:
    nb = int(np.ceil((HI - LO) / width))
    return np.clip(np.floor((v - LO) / width), 0, nb - 1).astype(np.int64)


def load(path: Path) -> pd.DataFrame:
    cols = ["trace", "label", "pid", "enqueue_ts", "run_start_ts", "run_ns", "run_idx",
            "censored", "remaining_ns", "elapsed_ns", *FEATURES, TARGET]
    dt = {c: "float32" for c in FEATURES + [TARGET]}
    dt.update(trace="category", label="category", pid="int32", enqueue_ts="int64",
              run_start_ts="int64", run_ns="float64", run_idx="int32", censored="int8",
              remaining_ns="int64", elapsed_ns="int64")
    return pd.read_csv(path, usecols=cols, dtype=dt)


class Snapshots:
    """Answers "what did the agent know about task X at time t?" for many
    (task, t) pairs at once, using the whole capture (train rows included:
    the agent has been running since the start)."""

    def __init__(self, df: pd.DataFrame):
        t0 = df.groupby("trace", observed=True).enqueue_ts.transform("min")
        tid = df.groupby(["trace", "pid"], observed=True, sort=False).ngroup().to_numpy(np.int64)
        self.t0 = t0.to_numpy(np.int64)
        rel = df.enqueue_ts.to_numpy(np.int64) - self.t0
        assert rel.max() < (1 << TSHIFT) and tid.max() < (1 << (63 - TSHIFT))
        self.tid = tid

        # rows in (task, time) order
        order = np.lexsort((rel, tid))
        self.row_key = (tid[order] << TSHIFT) | rel[order]
        self.row_nr = df.log2_nr_running.to_numpy()[order]

        # bursts: a new one starts at every run_idx == 0, and at every new task
        # (in case a task's first rows are requeues whose wakeup was dropped)
        otid = tid[order]
        first = (df.run_idx.to_numpy()[order] == 0) | np.r_[True, otid[1:] != otid[:-1]]
        bid = np.cumsum(first) - 1                       # burst of each ordered row
        firsts = order[first]                            # row index of each burst's start
        btid = tid[firsts]
        start = rel[firsts]
        run_end = (df.run_start_ts.to_numpy(np.int64) + df.run_ns.to_numpy()
                   .astype(np.int64))[order] - self.t0[order]
        end = pd.Series(run_end).groupby(bid).max().to_numpy()
        cens = pd.Series(df.censored.to_numpy()[order]).groupby(bid).max().to_numpy()
        end = np.where(cens == 1, (1 << TSHIFT) - 1, np.maximum(end, start))
        self.b_tid = btid
        self.b_start_key = (btid << TSHIFT) | start
        # must be sorted for searchsorted; bursts of a task do not overlap, but
        # guard against odd data (task id is in the high bits, so a running
        # maximum never crosses into the next task)
        self.b_end_key = np.maximum.accumulate((btid << TSHIFT) | end)
        self.b_hist = df[HIST].to_numpy(np.float32)[firsts]
        self.b_wake = df[WAKE].to_numpy(np.float32)[firsts]
        # first burst of every task, for "no completed burst yet"
        self.first_burst = pd.Series(np.arange(len(btid))).groupby(btid).min()

    def at(self, rows: np.ndarray, t_abs: np.ndarray):
        """Snapshot of the tasks of `rows` at absolute times `t_abs`."""
        tid = self.tid[rows]
        key = (tid << TSHIFT) | np.maximum(t_abs - self.t0[rows], 0)

        # runqueue length at the task's last enqueue <= t; also "known at all?"
        i = np.searchsorted(self.row_key, key, side="right") - 1
        known = (i >= 0) & ((self.row_key[np.maximum(i, 0)] >> TSHIFT) == tid)
        nr = self.row_nr[np.maximum(i, 0)]

        # history: after the last burst that ended by t
        j = np.searchsorted(self.b_end_key, key, side="right") - 1
        ended = (j >= 0) & (self.b_tid[np.maximum(j, 0)] == tid)
        nb = len(self.b_tid)
        h_idx = np.where(ended, np.minimum(j + 1, nb - 1),
                         self.first_burst.reindex(tid).to_numpy())
        hist = self.b_hist[h_idx]

        # wakeup context: of the last burst that started by t
        k = np.searchsorted(self.b_start_key, key, side="right") - 1
        started = (k >= 0) & (self.b_tid[np.maximum(k, 0)] == tid)
        wake = self.b_wake[np.maximum(k, 0)]
        wake[~started] = 0
        return known & started, nr, hist, wake


def predict(model, X: np.ndarray) -> np.ndarray:
    with torch.no_grad():
        out = [model(torch.from_numpy(X[i:i + 262144])).numpy()
               for i in range(0, len(X), 262144)]
    return np.concatenate(out).astype(np.float64)


# ---------------------------------------------------------------------------
# table designs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Design:
    name: str
    width: float = 1.0      # sleep / elapsed bucket width, log2 units
    nreq_r: int = 0         # requeue-count offset bins -R..R (0: estimated)
    nr_wake: bool = False   # index wakeup entries by runqueue length
    nr_req: bool = False    # index requeue entries by runqueue length

    def sizes(self) -> tuple[int, int]:
        nb = int(np.ceil((HI - LO) / self.width))
        wake = (nb + 1) * (NR_BINS if self.nr_wake else 1)
        req = nb * (2 * self.nreq_r + 1 if self.nreq_r else 1) * (NR_BINS if self.nr_req else 1)
        return wake, req


DESIGNS = [
    Design("A: sleep | elapsed"),
    Design("B: A + requeue count", nreq_r=2),
    Design("C: B + runqueue (wakeup)", nreq_r=2, nr_wake=True),
    Design("D: B + runqueue (both)", nreq_r=2, nr_wake=True, nr_req=True),
    Design("E: D with W=2", width=2.0, nreq_r=2, nr_wake=True, nr_req=True),
]


def nr_bin(v: np.ndarray) -> np.ndarray:
    return np.clip(np.floor(v), 0, NR_BINS - 1).astype(np.int64)


class Table:
    """Cell definition and per-cell feature values of one design."""

    def __init__(self, d: Design, tr: pd.DataFrame):
        self.d = d
        req = tr.is_requeue.to_numpy() == 1
        tw, tq = tr[~req], tr[req]
        # typical requeue count per elapsed bucket (the BPF side keeps this
        # small global array to turn the count into an offset)
        eb = bucket(tq.log2_elapsed.to_numpy(np.float64), d.width)
        med = pd.Series(np.floor(tq.log2_n_requeue.to_numpy())).groupby(eb).median()
        nb = int(np.ceil((HI - LO) / d.width))
        self.base = np.interp(np.arange(nb), med.index, med.to_numpy()).round()

        self.wake_feats = ["log2_sleep"] + (["log2_nr_running"] if d.nr_wake else [])
        self.req_feats = ["log2_elapsed", "log2_n_requeue"] + \
            (["log2_nr_running"] if d.nr_req else [])
        self.wake_rep = self._reps(self.wake_cells(tw), tw, self.wake_feats)
        self.req_rep = self._reps(self.req_cells(tq), tq, self.req_feats)

    def wake_cells(self, x: pd.DataFrame) -> pd.DataFrame:
        c = pd.DataFrame(index=x.index)
        c["c0"] = np.where(x.has_sleep.to_numpy() == 1,
                           bucket(x.log2_sleep.to_numpy(np.float64), self.d.width), -1)
        if self.d.nr_wake:
            c["c1"] = nr_bin(x.log2_nr_running.to_numpy())
        return c

    def req_cells(self, x: pd.DataFrame) -> pd.DataFrame:
        c = pd.DataFrame(index=x.index)
        eb = bucket(x.log2_elapsed.to_numpy(np.float64), self.d.width)
        c["c0"] = eb
        if self.d.nreq_r:
            off = np.floor(x.log2_n_requeue.to_numpy()) - self.base[eb]
            c["c1"] = np.clip(off, -self.d.nreq_r, self.d.nreq_r).astype(np.int64)
        if self.d.nr_req:
            c["c2"] = nr_bin(x.log2_nr_running.to_numpy())
        return c

    @staticmethod
    def _reps(cells: pd.DataFrame, x: pd.DataFrame, feats: list[str]):
        v = pd.concat([cells, x[feats].astype(np.float64)], axis=1)
        cols = list(cells.columns)
        return (v.groupby(cols)[feats].median(), v.groupby("c0")[feats].median(),
                v[feats].median())

    @staticmethod
    def _lookup(cells: pd.DataFrame, reps, feats) -> pd.DataFrame:
        full, by0, glob = reps
        cols = list(cells.columns)
        q = cells.reset_index(drop=True).merge(full, left_on=cols, right_index=True, how="left")
        for f in feats:      # cells never seen in training: fall back to the c0 row
            miss = q[f].isna()
            if miss.any():
                q.loc[miss, f] = q.loc[miss, "c0"].map(by0[f]).fillna(glob[f]).to_numpy()
        return q[feats]

    def values(self, te: pd.DataFrame) -> dict[str, np.ndarray]:
        """Per test enqueue: the value of every feature the looked-up cell
        stands for (NaN where the cell does not define the feature)."""
        req = te.is_requeue.to_numpy() == 1
        out = {f: np.full(len(te), np.nan) for f in ENQ + ["log2_sleep"]}
        w = self._lookup(self.wake_cells(te[~req]), self.wake_rep, self.wake_feats)
        r = self._lookup(self.req_cells(te[req]), self.req_rep, self.req_feats)
        for f in self.wake_feats:
            out[f][~req] = w[f].to_numpy()
        for f in self.req_feats:
            out[f][req] = r[f].to_numpy()
        # fixed parts of each entry kind
        out["is_requeue"] = req.astype(np.float64)
        out["log2_elapsed"][~req] = 0.0
        out["log2_n_requeue"][~req] = 0.0
        return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--model", type=Path, default=Path("models/run1"))
    ap.add_argument("--periods-ms", type=float, nargs="+", default=[1, 4, 16, 64, 256, 1000])
    ap.add_argument("--long-ns", type=float, default=1e6)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path,
                    default=Path(__file__).resolve().parents[2] / "graphs/02_prediction_results/data/optionb_sim.csv")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    model, meta = load_model(args.model)
    holdout = meta["args"].get("holdout_label") or []
    print(f"loading {args.dataset} ...", file=sys.stderr)
    df = load(args.dataset)
    part = split(df, holdout)
    te_idx = np.flatnonzero(part == "test")
    tr, te = df.iloc[np.flatnonzero(part == "train")], df.iloc[te_idx]
    y = te[TARGET].to_numpy(np.float64)
    long = te.remaining_ns.to_numpy() >= args.long_ns
    req = te.is_requeue.to_numpy() == 1
    print(f"test: {len(te):,} enqueues ({req.mean():.1%} requeues)", file=sys.stderr)

    results: list[dict] = []

    def record(design, entries, variant, period, pred, fallback=np.nan):
        m = metrics(np.minimum(pred, np.log2(CAP_NS)), y, long)
        r = {"design": design, "entries": entries, "variant": variant, "period_ms": period,
             "mae_all": m["all"]["mae_log2"], "within2x_all": m["all"]["within_2x"],
             "mae_long": m["long"]["mae_log2"], "within2x_long": m["long"]["within_2x"],
             "too_short_long": m["long"]["under_2x"], "fallback": fallback}
        results.append(r)
        print(f"{design:<26} {variant:<13} {period!s:>6} | MAE {r['mae_all']:.3f} "
              f"w2x {r['within2x_all']:.1%} | long MAE {r['mae_long']:.3f} "
              f"w2x {r['within2x_long']:.1%} short {r['too_short_long']:.1%}"
              + (f" | unseen {fallback:.1%}" if fallback == fallback else ""))

    # reference points
    base = baselines(tr, te)
    for name in ("EWMA 1/8", "MLFQ-style"):
        record(name, "", "baseline", "", base[name])
    exact = te[FEATURES].to_numpy(np.float32)
    record("BurstNet", "", "exact", "", predict(model, exact))

    fi = {f: i for i, f in enumerate(FEATURES)}
    tables = [Table(d, tr) for d in DESIGNS]
    cellv = [t.values(te) for t in tables]

    # buckets only: exact features, cell-defined ones replaced
    for d, cv in zip(DESIGNS, cellv):
        X = exact.copy()
        for f, v in cv.items():
            ok = ~np.isnan(v)
            X[ok, fi[f]] = v[ok]
        record(d.name, sum(d.sizes()), "buckets only", "", predict(model, X))

    # snapshots, shared by all designs for each refresh period
    snaps = Snapshots(df)
    fb_hist = np.zeros(len(HIST), dtype=np.float32)
    fb_hist[HIST.index("log2_weight")] = 10.0          # nice 0
    fb_nr = float(np.median(tr.log2_nr_running))
    t = te.enqueue_ts.to_numpy(np.int64)
    for T in [0.0, *args.periods_ms]:
        if T == 0:
            t_r = t - 1                                   # snapshot just before
        else:
            Tns = int(T * 1e6)
            phase = int(rng.integers(Tns))
            t_r = (t - phase) // Tns * Tns + phase
        known, nr, hist, wake = snaps.at(te_idx, t_r)
        hist[~known] = fb_hist
        nr = np.where(known, nr, fb_nr)
        # Wakeup entries describe a fresh burst: waker fields from the
        # snapshot, sleep from the cell, is_new only matters for unseen tasks
        # (which use the fallback table). Requeue entries keep the snapshot's
        # wakeup context of the current burst.
        wk = wake.copy()
        wk[~req, WAKE.index("has_sleep")] = te.has_sleep.to_numpy()[~req]
        wk[~req, WAKE.index("is_new")] = 0
        snapX = np.zeros((len(te), len(FEATURES)), dtype=np.float32)
        for j, f in enumerate(WAKE):
            snapX[:, fi[f]] = wk[:, j]
        for j, f in enumerate(HIST):
            snapX[:, fi[f]] = hist[:, j]
        snapX[:, fi["log2_nr_running"]] = nr
        for d, cv in zip(DESIGNS, cellv):
            X = snapX.copy()
            for f, v in cv.items():
                ok = ~np.isnan(v)
                X[ok, fi[f]] = v[ok]
            record(d.name, sum(d.sizes()), "table fresh" if T == 0 else "table",
                   T, predict(model, X), fallback=float((~known).mean()))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(results).to_csv(args.out, index=False)
    print(f"wrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
