#!/usr/bin/env python3
"""Userspace BurstNet agent for the burst scheduler's table mode (option B).

Usage (as root, while `burst -p table` is running):
    sudo python3 agent.py [--model models/run1] [--period-ms 16] [-i 1] [-q]

Every PERIOD ms it:
  1. reads every task's state from the task_state BPF map (one batch syscall);
  2. picks the tasks whose state changed since the last refresh (seq);
  3. for each, builds the 395 input rows of its prediction table: the task's
     history and wakeup context from the map, plus the features each table
     cell stands for (models/run1/table_spec.json, from export_table_spec.py);
  4. runs BurstNet on all rows at once and writes the tables back to the
     pred_tables map (one batch syscall).
At startup it also writes table_cfg: the requeue-count offsets and a fallback
table for tasks it has not seen yet. On exit it clears both, so the
scheduler goes back to its default slice.

--eevdf: no BPF scheduler at all. The kernel's own EEVDF schedules, and
scheds/burst_eevdf/bin/burst_trace only records the same task states. Every
PERIOD ms the agent predicts each changed task's burst at its next wakeup (one
row per task, not a table: EEVDF has one request per task) and, when it moved
by more than ~1.4x, sets it as the task's EEVDF request with
sched_setattr(sched_runtime) (Linux >= 6.12). EEVDF then gives the task the
deadline vruntime + request / weight and lets it run about that long, with its
own eligibility rule preventing starvation. On exit every changed task is set
back to the default request. In the stats line, "tables written/s" counts the
predictions made and "slices set/s" the sched_setattr calls.

Only numpy is needed (no torch): the network is evaluated from weights.json.
Feature definitions follow features.py; the map layout is
scheds/burst/burst_table.h.
"""
from __future__ import annotations

import os

# One BLAS thread. The matrices are small, and on a busy machine extra BLAS
# threads spin-wait for each other, stealing CPU from the workload and
# stretching every refresh. Must be set before numpy is imported.
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import argparse
import ctypes
import errno
import json
import signal
import struct
import sys
import time
from pathlib import Path

import numpy as np

PIN_DIR = "/sys/fs/bpf/burst"
CAP_NS = 100_000_000
N_ENTRIES = 395
TBL_NB = 13
MAX_TASKS = 32768
EWMA_PREEMPTED_ONE = 65536
SCHED_BATCH, SCHED_IDLE = 3, 5
MAX_RT_PRIO = 100
SCHED_PRIO_TO_WEIGHT = [
    88761, 71755, 56483, 46273, 36291, 29154, 23254, 18705, 14949, 11916,
    9548, 7620, 6100, 4904, 3906, 3121, 2501, 1991, 1586, 1277,
    1024, 820, 655, 526, 423, 335, 272, 215, 172, 137,
    110, 87, 70, 56, 45, 36, 29, 23, 18, 15,
]

# --- map layouts (burst_table.h) ----------------------------------------------

TASK_STATE = np.dtype([
    ("start_time", "<u8"), ("seq", "<u8"), ("tgid", "<i4"), ("prio", "<i4"),
    ("policy", "<u4"), ("has_sleep", "<u4"), ("sleep_ns", "<u8"),
    ("is_new", "<u4"), ("has_waker", "<u4"), ("waker_same_tgid", "<u4"),
    ("waker_idle", "<u4"), ("hist_n", "<u4"), ("prev_block_io", "<u4"),
    ("prev_ns", "<u8", (3,)), ("ewma_fast", "<u8"), ("ewma_slow", "<u8"),
    ("ewma_absdev", "<u8"), ("ewma_sleep", "<u8"), ("ewma_preempted", "<u4"),
    ("has_absdev", "<u4"), ("has_ewma_sleep", "<u4"), ("_pad", "<u4"),
], align=True)
PRED_TABLE = np.dtype([("start_time", "<u8"), ("pred_ns", "<u4", (N_ENTRIES,)),
                       ("_pad", "<u4")], align=True)
TABLE_CFG = np.dtype([("ready", "<u4"), ("nreq_base", "<i4", (TBL_NB,)),
                      ("fallback_ns", "<u4", (N_ENTRIES,))], align=True)
assert (TASK_STATE.itemsize, PRED_TABLE.itemsize, TABLE_CFG.itemsize) == (136, 1592, 1636), \
    "struct layout differs from burst_table.h"

# --- bpf() syscall --------------------------------------------------------------

_libc = ctypes.CDLL(None, use_errno=True)
SYS_BPF = {"x86_64": 321, "aarch64": 280}[os.uname().machine]
BPF_MAP_LOOKUP_ELEM, BPF_MAP_UPDATE_ELEM, BPF_MAP_DELETE_ELEM = 1, 2, 3
BPF_OBJ_GET = 7
BPF_MAP_LOOKUP_BATCH, BPF_MAP_UPDATE_BATCH = 24, 26


class _ObjGet(ctypes.Structure):
    _fields_ = [("pathname", ctypes.c_uint64), ("bpf_fd", ctypes.c_uint32),
                ("file_flags", ctypes.c_uint32), ("path_fd", ctypes.c_int32)]


class _Elem(ctypes.Structure):
    _fields_ = [("map_fd", ctypes.c_uint32), ("_pad", ctypes.c_uint32),
                ("key", ctypes.c_uint64), ("value", ctypes.c_uint64),
                ("flags", ctypes.c_uint64)]


class _Batch(ctypes.Structure):
    _fields_ = [("in_batch", ctypes.c_uint64), ("out_batch", ctypes.c_uint64),
                ("keys", ctypes.c_uint64), ("values", ctypes.c_uint64),
                ("count", ctypes.c_uint32), ("map_fd", ctypes.c_uint32),
                ("elem_flags", ctypes.c_uint64), ("flags", ctypes.c_uint64)]


def _bpf(cmd: int, attr: ctypes.Structure) -> int:
    ret = _libc.syscall(SYS_BPF, cmd, ctypes.byref(attr), ctypes.sizeof(attr))
    if ret < 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))
    return ret


def _addr(a: np.ndarray) -> int:
    return a.ctypes.data


class Map:
    def __init__(self, name: str, value_dtype: np.dtype, pin_dir: str = PIN_DIR):
        path = f"{pin_dir}/{name}".encode()
        self.buf = ctypes.create_string_buffer(path)
        self.fd = _bpf(BPF_OBJ_GET, _ObjGet(pathname=ctypes.addressof(self.buf)))
        self.vt = value_dtype

    def update(self, key: int, value: np.ndarray) -> None:
        k = np.array([key], dtype="<u4")
        _bpf(BPF_MAP_UPDATE_ELEM, _Elem(map_fd=self.fd, key=_addr(k), value=_addr(value)))

    def delete(self, key: int) -> None:
        k = np.array([key], dtype="<u4")
        try:
            _bpf(BPF_MAP_DELETE_ELEM, _Elem(map_fd=self.fd, key=_addr(k)))
        except OSError as e:
            if e.errno != errno.ENOENT:
                raise

    def dump(self, cap: int = MAX_TASKS) -> tuple[np.ndarray, np.ndarray]:
        """All (keys, values) of a hash map, in batches."""
        keys = np.empty(cap, dtype="<u4")
        vals = np.empty(cap, dtype=self.vt)
        token_in, token_out = np.zeros(1, "<u8"), np.zeros(1, "<u8")
        n, first = 0, True
        while n < cap:
            b = _Batch(in_batch=0 if first else _addr(token_in), out_batch=_addr(token_out),
                       keys=_addr(keys[n:]), values=_addr(vals[n:]),
                       count=cap - n, map_fd=self.fd)
            done = False
            try:
                _bpf(BPF_MAP_LOOKUP_BATCH, b)
            except OSError as e:
                if e.errno != errno.ENOENT:
                    raise
                done = True
            n += b.count
            if done:
                break
            token_in[:] = token_out
            first = False
        return keys[:n].copy(), vals[:n].copy()

    def update_batch(self, keys: np.ndarray, vals: np.ndarray) -> None:
        keys = np.ascontiguousarray(keys, dtype="<u4")
        vals = np.ascontiguousarray(vals, dtype=self.vt)
        if len(keys):
            _bpf(BPF_MAP_UPDATE_BATCH, _Batch(keys=_addr(keys), values=_addr(vals),
                                              count=len(keys), map_fd=self.fd))


# --- model ----------------------------------------------------------------------

class Net:
    """BurstNet forward pass in numpy (standardize, Linear+ReLU..., Linear)."""

    def __init__(self, model_dir: Path):
        meta = json.loads((model_dir / "meta.json").read_text())
        w = json.loads((model_dir / "weights.json").read_text())
        self.features: list[str] = meta["features"]
        self.mean = np.asarray(w["mean"], np.float32)
        self.inv_std = (1 / np.asarray(w["std"], np.float32)).astype(np.float32)
        self.layers = []
        i = 0
        while f"net.{i}.weight" in w:
            self.layers.append((np.asarray(w[f"net.{i}.weight"], np.float32).T.copy(),
                                np.asarray(w[f"net.{i}.bias"], np.float32)))
            i += 2
        self.cap_log2 = np.log2(meta.get("cap_ns", CAP_NS))

    def __call__(self, X: np.ndarray) -> np.ndarray:
        h = (X - self.mean) * self.inv_std
        for j, (W, b) in enumerate(self.layers):
            h = h @ W + b
            if j < len(self.layers) - 1:
                np.maximum(h, 0, out=h)
        return h[:, 0]

    def to_ns(self, log2_pred: np.ndarray) -> np.ndarray:
        return np.exp2(np.clip(log2_pred, 0, self.cap_log2)).astype(np.uint32)


# --- features -------------------------------------------------------------------

def log2p(x) -> np.ndarray:
    return np.log2(1 + np.asarray(x, dtype=np.float64))


class Builder:
    """Turns task states into the 395 x F input matrix of each task's table."""

    def __init__(self, features: list[str], spec: dict):
        self.fi = {f: i for i, f in enumerate(features)}
        self.F = len(features)
        cf = spec["cell_features"]
        cells = spec["cells"]
        self.cell = np.zeros((N_ENTRIES, len(cf)), np.float32)
        self.cell_set = np.zeros((N_ENTRIES, len(cf)), bool)   # False: from the task
        for i, row in enumerate(cells):
            for j, v in enumerate(row):
                if v is not None:
                    self.cell[i, j], self.cell_set[i, j] = v, True
        self.cell_cols = [self.fi[f] for f in cf]
        self.n_wake = spec["n_wake"]
        self.nreq_base = np.asarray(spec["nreq_base"], np.int32)
        weights = np.asarray(SCHED_PRIO_TO_WEIGHT, np.float64)
        self.log2_weight = np.full(256, np.log2(1024.0))
        self.log2_weight[MAX_RT_PRIO:MAX_RT_PRIO + 40] = np.log2(weights)

    def task_rows(self, s: np.ndarray) -> np.ndarray:
        """Per-task features (n x F), cell features left at 0."""
        fi, X = self.fi, np.zeros((len(s), self.F), np.float32)
        hist_n = s["hist_n"].astype(np.float64)
        prio = np.clip(s["prio"], 0, 255)
        X[:, fi["log2_sleep"]] = np.where(s["has_sleep"] > 0, log2p(s["sleep_ns"]), 0)
        X[:, fi["has_sleep"]] = s["has_sleep"] > 0
        X[:, fi["is_new"]] = s["is_new"] > 0
        X[:, fi["has_waker"]] = s["has_waker"] > 0
        X[:, fi["waker_same_tgid"]] = s["waker_same_tgid"] > 0
        X[:, fi["waker_idle"]] = s["waker_idle"] > 0
        X[:, fi["log2_weight"]] = self.log2_weight[prio]
        X[:, fi["is_batch"]] = s["policy"] == SCHED_BATCH
        X[:, fi["is_idle_policy"]] = s["policy"] == SCHED_IDLE
        X[:, fi["has_hist"]] = hist_n > 0
        X[:, fi["log2_hist_n"]] = log2p(hist_n)
        for k in range(3):     # bursts that did not happen are 0 in the map
            X[:, fi[f"log2_prev{k + 1}"]] = log2p(s["prev_ns"][:, k])
        X[:, fi["log2_ewma_fast"]] = log2p(s["ewma_fast"])
        X[:, fi["log2_ewma_slow"]] = log2p(s["ewma_slow"])
        X[:, fi["log2_ewma_absdev"]] = log2p(s["ewma_absdev"])
        X[:, fi["ewma_preempted"]] = s["ewma_preempted"] / EWMA_PREEMPTED_ONE
        X[:, fi["log2_ewma_sleep"]] = log2p(s["ewma_sleep"])
        X[:, fi["prev_block_io"]] = s["prev_block_io"] > 0
        return X

    def table_rows(self, T: np.ndarray) -> np.ndarray:
        """(n x F) per-task rows -> (n * 395 x F) table rows."""
        n = len(T)
        X = np.repeat(T[:, None, :], N_ENTRIES, axis=1)       # n x 395 x F
        for j, c in enumerate(self.cell_cols):
            m = self.cell_set[:, j]
            X[:, m, c] = self.cell[m, j]
        # a wakeup entry describes a fresh burst (as in sim_table.py)
        X[:, :self.n_wake, self.fi["is_new"]] = 0
        return X.reshape(n * N_ENTRIES, self.F)

    def compile(self, net: "Net") -> None:
        """Precompute the per-cell half of the first layer.

        A table row is the task's features with some columns replaced by the
        cell's values (mask M). So the first layer's pre-activation splits:
            z1[t, c] = (T_std[t] * ~M[c]) @ W1  +  (b1 + (C_std[c] * M[c]) @ W1)
        The second term is fixed per cell (computed here); the first depends
        only on the task and on which columns the cell replaces, and cells
        come in only two mask patterns (wakeup, requeue). This avoids building
        the n x 395 x F input matrix at every refresh.
        """
        F = self.F
        M = np.zeros((N_ENTRIES, F), bool)
        C = np.zeros((N_ENTRIES, F), np.float32)
        for j, c in enumerate(self.cell_cols):
            M[:, c] = self.cell_set[:, j]
            C[:, c] = self.cell[:, j]
        M[:self.n_wake, self.fi["is_new"]] = True          # fresh burst: is_new = 0
        W1, b1 = net.layers[0]
        Cstd = (C - net.mean) * net.inv_std
        self.q = (b1 + np.where(M, Cstd, 0) @ W1).astype(np.float32)      # 395 x H
        pats, self.group = np.unique(M, axis=0, return_inverse=True)
        self.group = self.group.ravel()
        # W1 with the replaced rows zeroed, one per pattern: F x H each
        self.w_pat = [np.where(~p[:, None], W1, 0).astype(np.float32) for p in pats]
        self.net = net

    def predict(self, T: np.ndarray) -> np.ndarray:
        """(n x F) task rows -> (n x 395) predicted log2 remaining burst."""
        net = self.net
        Tstd = (T - net.mean) * net.inv_std
        h = np.empty((len(T), N_ENTRIES, self.q.shape[1]), np.float32)
        for g, W in enumerate(self.w_pat):
            m = self.group == g
            h[:, m] = (Tstd @ W)[:, None, :] + self.q[m]
        np.maximum(h, 0, out=h)
        h = h.reshape(len(T) * N_ENTRIES, -1)
        for j, (W, b) in enumerate(net.layers[1:], 1):
            h = h @ W + b
            if j < len(net.layers) - 1:
                np.maximum(h, 0, out=h)
        return h[:, 0].reshape(len(T), N_ENTRIES)

    def fallback_rows(self) -> np.ndarray:
        """Inputs for a task the agent has not seen: no history, nice 0."""
        s = np.zeros(1, TASK_STATE)
        s["prio"] = 120
        return self.table_rows(self.task_rows(s))


# --- EEVDF mode: per-task request via sched_setattr ------------------------------

SYS_SCHED_SETATTR = {"x86_64": 314, "aarch64": 274}[os.uname().machine]
SYS_SCHED_GETATTR = {"x86_64": 315, "aarch64": 275}[os.uname().machine]
SCHED_ATTR = "IIQiIQQQII"           # struct sched_attr, version 1 (56 bytes)
SCHED_FLAG_RESET_ON_FORK = 0x01
FAIR_POLICIES = (0, SCHED_BATCH, SCHED_IDLE)   # SCHED_NORMAL, BATCH, IDLE


def set_request(tid: int, ns: int) -> bool:
    """Set a fair task's EEVDF request (0: back to the default), keeping its
    policy and nice value. False if the task is gone or not a fair task."""
    buf = ctypes.create_string_buffer(56)
    if _libc.syscall(SYS_SCHED_GETATTR, tid, buf, 56, 0):
        return False
    _, pol, flags, nice, prio, *_ = struct.unpack(SCHED_ATTR, buf.raw)
    if pol not in FAIR_POLICIES:
        return False
    attr = struct.pack(SCHED_ATTR, 56, pol, flags & SCHED_FLAG_RESET_ON_FORK,
                       nice, prio, ns, 0, 0, 0, 0)
    return _libc.syscall(SYS_SCHED_SETATTR, tid, ctypes.c_char_p(attr), 0) == 0


def nr_running_per_cpu() -> float:
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("procs_running"):
                return max(1.0, int(line.split()[1]) / os.cpu_count())
    return 1.0


def run_eevdf(args, net: "Net", bld: "Builder") -> int:
    try:
        st_map = Map("task_state", TASK_STATE, args.pin_dir)
    except OSError as e:
        sys.exit(f"cannot open {args.pin_dir}/task_state ({e.strerror}): "
                 "is scheds/burst_eevdf/bin/burst_trace running, and are you root?")
    fi = bld.fi
    lo, hi = args.min_us * 1000, args.max_us * 1000
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    print(f"agent running (EEVDF requests{', dry run' if args.dry_run else ''}): "
          f"model {args.model.name}, refresh every {args.period_ms:g} ms, "
          f"request {args.min_us:g}..{args.max_us:g} us (Ctrl-C to stop)", flush=True)

    seen: dict[int, tuple[int, int]] = {}     # tid -> (start_time, seq) last predicted
    req: dict[int, int] = {}                  # tid -> request we set (ns)
    period = args.period_ms / 1000
    next_t = time.monotonic()
    last_print = next_t
    acc = {"refresh": 0, "tasks": 0, "set": 0, "busy": 0.0, "max": 0.0, "overrun": 0}
    hist = np.zeros(4, np.int64)              # requests set: <0.5, <2, <6, >=6 ms
    cpu0 = time.process_time()
    try:
        while not stop:
            t0 = time.monotonic()
            keys, s = st_map.dump()
            if len(keys):
                st_seq = list(zip(s["start_time"].tolist(), s["seq"].tolist()))
                changed = np.fromiter((seen.get(k) != v for k, v in zip(keys.tolist(), st_seq)),
                                      bool, len(keys))
            else:
                changed = np.zeros(0, bool)
            if changed.any():
                ck, cs = keys[changed], s[changed]
                X = bld.task_rows(cs)               # a wakeup: a fresh burst
                X[:, fi["is_requeue"]] = 0
                X[:, fi["log2_elapsed"]] = 0
                X[:, fi["log2_n_requeue"]] = 0
                X[:, fi["is_new"]] = 0
                X[:, fi["log2_nr_running"]] = np.log2(1 + nr_running_per_cpu())
                pred = np.clip(net.to_ns(net(X)).astype(np.int64), lo, hi)
                for k, p, v in zip(ck.tolist(), pred.tolist(), zip(cs["start_time"].tolist(),
                                                                  cs["seq"].tolist())):
                    seen[k] = v
                    old = req.get(k)
                    if old and abs(np.log2(p / old)) < 0.5:
                        continue                    # within ~1.4x: leave it
                    if args.dry_run or set_request(k, p):
                        req[k] = p
                        acc["set"] += 1
                        hist[np.searchsorted([500_000, 2_000_000, 6_000_000], p, "right")] += 1
            if len(seen) > 2 * max(len(keys), 1024):
                live = set(keys.tolist())
                seen = {k: v for k, v in seen.items() if k in live}
                req = {k: v for k, v in req.items() if k in live}

            busy = time.monotonic() - t0
            acc["refresh"] += 1
            acc["tasks"] += int(changed.sum())
            acc["busy"] += busy
            acc["max"] = max(acc["max"], busy)
            next_t += period
            now = time.monotonic()
            if next_t < now:
                acc["overrun"] += 1
                next_t = now
            if not args.quiet and now - last_print >= args.interval:
                el = now - last_print
                r = max(acc["refresh"], 1)
                tot = max(hist.sum(), 1)
                print(f"tasks {len(keys):5d}  refreshes/s {acc['refresh'] / el:5.0f}  "
                      f"tables written/s {acc['tasks'] / el:6.0f} "
                      f"({acc['tasks'] / r:5.1f}/refresh)  "
                      f"refresh time avg {1e3 * acc['busy'] / r:5.2f} ms "
                      f"max {1e3 * acc['max']:5.2f} ms  overruns {acc['overrun']}  "
                      f"agent CPU {100 * (time.process_time() - cpu0) / el:4.1f}%  "
                      f"slices set/s {acc['set'] / el:6.0f}  requests set <0.5/<2/<6/>=6 ms: "
                      + "/".join(f"{100 * x / tot:.0f}%" for x in hist),
                      flush=True)
                cpu0 = time.process_time()
                acc = dict.fromkeys(acc, 0)
                acc["busy"] = acc["max"] = 0.0
                hist[:] = 0
                last_print = now
            time.sleep(max(0.0, next_t - time.monotonic()))
    finally:
        n = sum(set_request(k, 0) for k in req) if not args.dry_run else 0
        print(f"agent stopped; {n} tasks set back to the default request", flush=True)
    return 0


# --- main loop ------------------------------------------------------------------

stop = False


def on_signal(*_):
    global stop
    stop = True


def main() -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=here / "models/run1")
    ap.add_argument("--period-ms", type=float, default=16.0)
    ap.add_argument("-i", "--interval", type=float, default=1.0, help="stats interval (s)")
    ap.add_argument("-q", "--quiet", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="do all the work but write nothing to BPF (the scheduler keeps "
                         "its default slice): measures the agent's overhead alone")
    ap.add_argument("--eevdf", action="store_true",
                    help="no BPF scheduler: set each task's EEVDF request instead "
                         "(needs scheds/burst_eevdf/bin/burst_trace running)")
    ap.add_argument("--pin-dir", default=None,
                    help=f"where the task_state map is pinned (default {PIN_DIR}, "
                         "or /sys/fs/bpf/burst_eevdf with --eevdf)")
    ap.add_argument("--min-us", type=float, default=250, help="--eevdf: smallest request")
    ap.add_argument("--max-us", type=float, default=12000, help="--eevdf: largest request")
    args = ap.parse_args()
    if args.pin_dir is None:
        args.pin_dir = "/sys/fs/bpf/burst_eevdf" if args.eevdf else PIN_DIR

    net = Net(args.model)
    spec_path = args.model / "table_spec.json"
    if not spec_path.exists():
        sys.exit(f"{spec_path} missing: run export_table_spec.py first")
    spec = json.loads(spec_path.read_text())
    if spec["n_wake"] + spec["n_req"] != N_ENTRIES:
        sys.exit("table_spec.json does not match burst_table.h")
    bld = Builder(net.features, spec)
    if args.eevdf:
        return run_eevdf(args, net, bld)
    bld.compile(net)

    try:
        st_map = Map("task_state", TASK_STATE)
        tbl_map = Map("pred_tables", PRED_TABLE)
        cfg_map = Map("table_cfg", TABLE_CFG)
    except OSError as e:
        sys.exit(f"cannot open the scheduler's maps in {PIN_DIR} ({e.strerror}): "
                 "is `burst -p table` running, and are you root?")

    cfg = np.zeros(1, TABLE_CFG)
    cfg["nreq_base"][0] = bld.nreq_base
    cfg["fallback_ns"][0] = net.to_ns(net(bld.fallback_rows()))
    cfg["ready"] = 1
    if not args.dry_run:
        cfg_map.update(0, cfg)

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    print(f"agent running{' (dry run)' if args.dry_run else ''}: model {args.model.name}, refresh every {args.period_ms:g} ms "
          f"(Ctrl-C to stop)", flush=True)

    seen: dict[int, tuple[int, int]] = {}      # tid -> (start_time, seq) last written
    written: set[int] = set()
    period = args.period_ms / 1000
    next_t = time.monotonic()
    last_print = next_t
    acc = {"refresh": 0, "tasks": 0, "busy": 0.0, "max": 0.0, "overrun": 0}
    cpu0 = time.process_time()
    try:
        while not stop:
            t0 = time.monotonic()
            keys, s = st_map.dump()
            if len(keys):
                st_seq = list(zip(s["start_time"].tolist(), s["seq"].tolist()))
                changed = np.fromiter((seen.get(k) != v for k, v in zip(keys.tolist(), st_seq)),
                                      bool, len(keys))
            else:
                changed = np.zeros(0, bool)
            if changed.any():
                ck, cs = keys[changed], s[changed]
                pred = net.to_ns(bld.predict(bld.task_rows(cs)))
                out = np.zeros(len(ck), PRED_TABLE)
                out["start_time"] = cs["start_time"]
                out["pred_ns"] = pred.reshape(len(ck), N_ENTRIES)
                if not args.dry_run:
                    tbl_map.update_batch(ck, out)
                for k, v in zip(ck.tolist(), zip(cs["start_time"].tolist(), cs["seq"].tolist())):
                    seen[k] = v
                written.update(ck.tolist())
            # forget tasks that have exited (BPF already deleted their entries)
            if len(seen) > 2 * max(len(keys), 1024):
                live = set(keys.tolist())
                seen = {k: v for k, v in seen.items() if k in live}
                written &= live

            busy = time.monotonic() - t0
            acc["refresh"] += 1
            acc["tasks"] += int(changed.sum())
            acc["busy"] += busy
            acc["max"] = max(acc["max"], busy)
            next_t += period
            now = time.monotonic()
            if next_t < now:                      # took longer than a period
                acc["overrun"] += 1
                next_t = now
            if not args.quiet and now - last_print >= args.interval:
                el = now - last_print
                r = max(acc["refresh"], 1)
                print(f"tasks {len(keys):5d}  refreshes/s {acc['refresh'] / el:5.0f}  "
                      f"tables written/s {acc['tasks'] / el:6.0f} "
                      f"({acc['tasks'] / r:5.1f}/refresh)  "
                      f"refresh time avg {1e3 * acc['busy'] / r:5.2f} ms "
                      f"max {1e3 * acc['max']:5.2f} ms  overruns {acc['overrun']}  "
                      f"agent CPU {100 * (time.process_time() - cpu0) / el:4.1f}%",
                      flush=True)
                cpu0 = time.process_time()
                acc = dict.fromkeys(acc, 0)
                acc["busy"] = acc["max"] = 0.0
                last_print = now
            time.sleep(max(0.0, next_t - time.monotonic()))
    finally:
        # hand control back to the default slice
        try:
            cfg_map.update(0, np.zeros(1, TABLE_CFG))
            for k in written:
                tbl_map.delete(k)
        except OSError:
            pass                                  # the scheduler is already gone
        print("agent stopped; tables cleared", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
