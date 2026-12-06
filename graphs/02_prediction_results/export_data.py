#!/usr/bin/env python3
"""Export the numbers behind the report figures into small CSV files for Octave.

Usage (from the repository root, with the ML virtualenv active):
    python graphs/02_prediction_results/export_data.py [--model ml/neural_net/models/run1]
                                 [--dataset ml/neural_net/data/enqueues.csv]

Octave cannot load a PyTorch model, so this script does the model-dependent
work once: it rebuilds exactly the same train/validation/test split that
train.py used (same function, same seed), runs BurstNet and every baseline on
the test set, and writes the results to graphs/02_prediction_results/data/:

  history.csv        training curve: epoch, train L1, validation L1
  metrics.csv        per model: error on all enqueues and on long ones
                     (copied from the model's meta.json, i.e. the reported numbers)
  per_label.csv      per workload: MAE log2 of every model (from meta.json)
  test_sample.csv    a random sample of test enqueues: actual value and each
                     model's prediction (log2 ns), workload id, wakeup/requeue
  target_hist.csv    histogram of the target over the WHOLE dataset, by kind
  timeline.csv       consecutive enqueues of one thread from the test set,
                     with actual and predicted values (for the example plot)
  labels.txt         workload names, in the order of the workload ids
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "neural_net"))

from common import CAP_NS, TARGET, load_model          # noqa: E402
from train import baselines, load, split, subsample    # noqa: E402

MODELS = ["global median", "prev burst", "EWMA 1/2", "EWMA 1/8", "MLFQ-style",
          "linear", "BurstNet"]
COLS = ["global_median", "prev_burst", "ewma_half", "ewma_eighth", "mlfq",
        "linear", "burstnet"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=ROOT / "ml/neural_net/models/run1")
    ap.add_argument("--dataset", type=Path, default=ROOT / "ml/neural_net/data/enqueues.csv")
    ap.add_argument("--sample", type=int, default=200_000,
                    help="test enqueues to export for the distribution plots")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "data")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    model, meta = load_model(args.model)
    margs = meta["args"]

    # --- numbers straight from training (exactly what train.py reported) ---
    pd.DataFrame(meta["history"]).to_csv(args.out / "history.csv", index=False)

    rows = []
    for name in MODELS:
        m = meta["test_metrics"][name]
        rows.append({"model": name,
                     "mae_all": m["all"]["mae_log2"], "within2x_all": m["all"]["within_2x"],
                     "mae_long": m["long"]["mae_log2"], "within2x_long": m["long"]["within_2x"],
                     "too_short_long": m["long"]["under_2x"]})
    pd.DataFrame(rows).to_csv(args.out / "metrics.csv", index=False)

    labels = sorted(meta["test_mae_per_label"])
    (args.out / "labels.txt").write_text("\n".join(labels) + "\n")
    pl = pd.DataFrame([{"label_id": i + 1, **{c: meta["test_mae_per_label"][lab][n]
                                              for c, n in zip(COLS, MODELS)}}
                       for i, lab in enumerate(labels)])
    pl.to_csv(args.out / "per_label.csv", index=False)

    # --- recreate the test set and the predictions ---
    print("loading dataset ...")
    df = load([args.dataset])

    # target distribution over the whole dataset (before splitting)
    edges = np.arange(np.floor(df[TARGET].min()), np.log2(CAP_NS) + 0.5, 0.25)
    hw, _ = np.histogram(df.loc[df.is_requeue == 0, TARGET], bins=edges)
    hr, _ = np.histogram(df.loc[df.is_requeue == 1, TARGET], bins=edges)
    pd.DataFrame({"bin_left": edges[:-1], "wakeup": hw, "requeue": hr}) \
        .to_csv(args.out / "target_hist.csv", index=False)

    df["split"] = split(df, margs["holdout_label"])
    per = margs["max_train_per_trace"] or None
    train = subsample(df[df.split == "train"], per, margs["seed"])
    test = df[df.split == "test"].copy()
    del df
    print(f"test set: {len(test):,} enqueues (training used {len(train):,})")

    preds = baselines(train, test)
    with torch.no_grad():
        preds["BurstNet"] = model(torch.tensor(test[meta["features"]].to_numpy(np.float32))).numpy()
    for c, n in zip(COLS, MODELS):
        test[c] = preds[n]

    # sanity check: recomputed BurstNet error must match the reported one
    mae = float(np.abs(test.burstnet - test[TARGET]).mean())
    reported = meta["test_metrics"]["BurstNet"]["all"]["mae_log2"]
    print(f"BurstNet MAE log2 recomputed {mae:.4f}, reported {reported:.4f}")
    if abs(mae - reported) > 1e-3:
        print("ERROR: test set differs from the one used in training", file=sys.stderr)
        return 1

    lab_id = {lab: i + 1 for i, lab in enumerate(labels)}
    test["label_id"] = test.label.astype(str).map(lab_id)
    out_cols = ["label_id", "is_requeue", TARGET, *COLS]
    smp = test.sample(min(args.sample, len(test)), random_state=0)
    smp[out_cols].rename(columns={TARGET: "actual"}).round(4) \
        .to_csv(args.out / "test_sample.csv", index=False)

    # --- one thread's consecutive enqueues, for the example timeline ---
    # Pick, in the 'mixed' workload, the thread whose test enqueues vary the
    # most (a mix of short and long remaining bursts makes a readable example).
    full = pd.read_csv(args.dataset, usecols=["trace", "pid", "proc", "enqueue_ts"],
                       dtype={"trace": "category", "proc": "category"})
    test = test.join(full[["pid", "proc"]], how="left")
    pick_from = test[test.label.astype(str) == "mixed"]
    if pick_from.empty:
        pick_from = test
    counts = pick_from.groupby("pid", observed=True)[TARGET].agg(["size", "std"])
    counts = counts[counts["size"] >= 120]
    pid = counts["std"].idxmax() if len(counts) else pick_from.pid.mode()[0]
    tl = pick_from[pick_from.pid == pid].sort_values("enqueue_ts").head(120)
    tl = tl[["is_requeue", TARGET, "ewma_eighth", "mlfq", "burstnet"]] \
        .rename(columns={TARGET: "actual"}).round(4)
    tl.insert(0, "idx", np.arange(1, len(tl) + 1))
    tl.to_csv(args.out / "timeline.csv", index=False)
    proc = str(pick_from.loc[pick_from.pid == pid, "proc"].iloc[0])
    (args.out / "timeline_task.txt").write_text(f"{proc} (pid {pid}), workload mixed\n")

    print(f"wrote CSV files to {args.out}/  (timeline task: {proc}, pid {pid})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
