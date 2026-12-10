#!/usr/bin/env python3
"""Label which threads the aquarium's frame times depend on.

For every frame interval (between two consecutive requestAnimationFrame
callbacks) and every thread, measure how long the thread sat runnable but not
running (run-queue wait: from wakeup or preemption until switched in). A
thread is a candidate *critical* thread if its waiting goes with slow frames:

  rho     Spearman correlation between the thread's wait in a frame interval
          and that interval's length (over all frames)
  excess  mean wait in slow frames minus mean wait in normal frames (ms);
          slow = longer than 1.5 x the median frame interval

Threads are named by role so they can be matched across captures (pids
differ): <process role>/<thread name>, e.g. renderer/Compositor. Chromium
processes are told apart by the threads they contain; "(main)" marks a
process's main thread.

  python3 label.py captures/aq_load8_a captures/aq_load8_b
  -> per capture: labels.csv; and a comparison of the two
"""
import argparse
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

SLOW = 1.5


def meta(d):
    return dict(l.split("=", 1) for l in (d / "meta.txt").read_text().split("\n") if "=" in l)


def roles(sw):
    threads = defaultdict(set)
    for tg, comm in zip(sw.next_tgid, sw.next_comm):
        threads[tg].add(comm)
    role = {}
    for tg, names in threads.items():
        if "VizCompositorTh" in names or "CrGpuMain" in names:
            role[tg] = "chromium-gpu"
        elif "Compositor" in names and "Chrome_ChildIOT" in names:
            role[tg] = "chromium-renderer"
        elif "Chrome_IOThread" in names:
            role[tg] = "chromium-browser"
        elif any(n.startswith("stress-ng") for n in names):
            role[tg] = "stress-ng"
        else:
            role[tg] = None   # filled from the main thread's name below
    return role


def waits(sw, wk):
    """Per pid: sorted arrays of (start, end) of run-queue waits."""
    ev = pd.concat([
        pd.DataFrame({"ts": wk.ts_ns, "pid": wk.pid, "kind": 0}),                     # becomes runnable
        pd.DataFrame({"ts": sw.ts_ns[sw.prev_state == 0], "pid": sw.prev_pid[sw.prev_state == 0], "kind": 0}),  # preempted
        pd.DataFrame({"ts": sw.ts_ns, "pid": sw.next_pid, "kind": 1}),                # switched in
    ]).sort_values(["pid", "ts", "kind"], kind="stable")
    out = {}
    for pid, g in ev.groupby("pid", sort=False):
        if pid == 0:
            continue
        ts, kind = g.ts.to_numpy(), g.kind.to_numpy()
        s, e, start = [], [], None
        for t, k in zip(ts, kind):
            if k == 0:
                if start is None:
                    start = t
            elif start is not None:
                s.append(start)
                e.append(t)
                start = None
        if s:
            out[pid] = (np.array(s), np.array(e))
    return out


def overlap(s, e, edges):
    """Total time inside [s, e) intervals within each [edges[k], edges[k+1])."""
    cum = np.concatenate([[0], np.cumsum(e - s)])

    def W(t):
        j = np.searchsorted(s, t, side="right") - 1
        base = np.where(j >= 0, cum[np.maximum(j, 0)], 0)
        part = np.where(j >= 0, np.clip(t - s[np.maximum(j, 0)], 0, (e - s)[np.maximum(j, 0)]), 0)
        return base + part
    w = W(edges)
    return np.diff(w)


def analyse(d):
    m = meta(d)
    off = int(m["realtime_start_ns"]) - int(m["monotonic_start_ns"])
    frames = np.sort(np.loadtxt(d / "frames_epoch.txt") * 1e6 - off).astype(np.int64)
    sw = pd.read_csv(d / "switch.csv")
    wk = pd.read_csv(d / "wakeup.csv")
    t_lo, t_hi = sw.ts_ns.min(), sw.ts_ns.max()
    frames = frames[(frames > t_lo) & (frames < t_hi)]
    # skip the first 5 s (page start-up)
    frames = frames[frames > frames[0] + 5e9]
    dur = np.diff(frames) / 1e6                         # ms
    slow = dur > SLOW * np.median(dur)
    role = roles(sw)
    names = {}
    for pid, tg, comm in zip(sw.next_pid, sw.next_tgid, sw.next_comm):
        names[pid] = (tg, comm)
    for tg in role:
        if role[tg] is None:
            role[tg] = names.get(tg, (tg, f"tgid{tg}"))[1]
    W = waits(sw, wk)
    rows = []
    for pid, (s, e) in W.items():
        tg, comm = names.get(pid, (None, "?"))
        w = overlap(s, e, frames) / 1e6                 # ms of waiting per frame interval
        active = (w > 0).mean()
        if active < 0.02:                               # waits in < 2 % of frames: no evidence
            continue
        rho = spearmanr(w, dur).statistic
        rows.append({"pid": pid, "key": f"{role.get(tg)}/{comm}{' (main)' if pid == tg else ''}",
                     "active": round(active, 3), "mean_wait_ms": round(w.mean(), 3),
                     "rho": round(rho, 3),
                     "excess_ms": round(w[slow].mean() - w[~slow].mean(), 3)})
    lab = pd.DataFrame(rows).sort_values("rho", ascending=False)
    lab.to_csv(d / "labels.csv", index=False)
    info = {"frames": len(dur), "median_ms": np.median(dur), "slow_pct": 100 * slow.mean(),
            "p99_ms": np.percentile(dur, 99)}
    return lab, info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("captures", nargs="+", type=Path)
    ap.add_argument("--top", type=int, default=25)
    a = ap.parse_args()
    labs = {}
    for d in a.captures:
        lab, info = analyse(d)
        labs[d.name] = lab
        print(f"== {d.name}: {info['frames']} frames, median {info['median_ms']:.1f} ms, "
              f"p99 {info['p99_ms']:.1f} ms, slow (> {SLOW}x median) {info['slow_pct']:.1f} %")
        print(lab.head(a.top).to_string(index=False))
        print()
    if len(labs) > 1:
        # agreement between captures, per thread key (several pids can share a key: mean)
        agg = {k: v.groupby("key").rho.mean() for k, v in labs.items()}
        both = pd.concat(agg, axis=1).dropna()
        print(f"agreement of rho across captures ({len(both)} thread keys in both): "
              f"Spearman {spearmanr(both.iloc[:, 0], both.iloc[:, 1]).statistic:.2f}")
        both["mean"] = both.mean(axis=1)
        print(both.sort_values("mean", ascending=False).head(a.top).round(3).to_string())


if __name__ == "__main__":
    sys.exit(main())
