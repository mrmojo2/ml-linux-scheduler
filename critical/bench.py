#!/usr/bin/env python3
"""Intervention test: give a chosen set of threads a short EEVDF request
while the aquarium runs under load, and measure the frame rate.

This is the cause-and-effect check of the labels from label.py (correlation
cannot tell whether a thread's waiting causes slow frames or only happens
with them) and the upper bound for a classifier: if boosting the hand-picked
critical threads does not beat boosting everything, a model that finds them
cannot either.

Sets (a booster re-applies them every 0.5 s, so new threads are caught):
  none        plain EEVDF
  all         every fair thread on the machine (incl. the CPU hogs)
  chromium    every thread of every Chromium process (by process name)
  top2        renderer main + GPU-process main thread
  critical    top2 + renderer Chrome_ChildIOT, renderer Compositor,
              GPU VizCompositorTh, GPU chromium:gdrv0, kwin_wayland main

  sudo python3 bench.py --runs 3 none all chromium top2 critical
  -> results/<set>/aquarium.csv, frames/, booster log

--vsync: Chromium synced to the display (as a user sees it; the default, like
benchmark/aquarium, renders as fast as possible). Then the useful measure is
missed_pct: frames that took longer than 1.5 refresh intervals, i.e. at least
one refresh was missed (a visible stutter).
"""
import argparse
import csv
import ctypes
import os
import random
import struct
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "benchmark" / "aquarium"))
import run_aquarium as aq  # noqa: E402

SYS_SCHED_SETATTR, SYS_SCHED_GETATTR = 314, 315
SCHED_ATTR = "IIQiIQQQII"
FAIR = (0, 3, 5)                      # SCHED_OTHER, SCHED_BATCH, SCHED_IDLE
_libc = ctypes.CDLL(None, use_errno=True)

CRITICAL = {("chromium-renderer", "main"), ("chromium-gpu", "main"),
            ("chromium-renderer", "Chrome_ChildIOT"), ("chromium-renderer", "Compositor"),
            ("chromium-gpu", "VizCompositorTh"), ("chromium-gpu", "chromium:gdrv0"),
            ("kwin_wayland", "main")}
TOP2 = {("chromium-renderer", "main"), ("chromium-gpu", "main")}


def set_request(tid, ns):
    buf = ctypes.create_string_buffer(56)
    if _libc.syscall(SYS_SCHED_GETATTR, tid, buf, 56, 0):
        return False
    _, pol, flags, nice, prio, *_ = struct.unpack(SCHED_ATTR, buf.raw)
    if pol not in FAIR:
        return False
    attr = struct.pack(SCHED_ATTR, 56, pol, flags & 1, nice, prio, ns, 0, 0, 0, 0)
    return _libc.syscall(SYS_SCHED_SETATTR, tid, ctypes.c_char_p(attr), 0) == 0


def comm(path):
    try:
        return (path / "comm").read_text().strip()
    except OSError:
        return None


def threads():
    """Yield (tid, process role, thread name or 'main')."""
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        pc = comm(p)
        try:
            tids = [t for t in (p / "task").iterdir()]
        except OSError:
            continue
        names = {t.name: comm(t) for t in tids}
        role = pc
        if pc and pc.startswith("chromium"):
            v = set(names.values())
            role = ("chromium-gpu" if "VizCompositorTh" in v or "CrGpuMain" in v else
                    "chromium-renderer" if "Compositor" in v and "Chrome_ChildIOT" in v else
                    "chromium-browser" if "Chrome_IOThread" in v else "chromium-other")
        for tid, n in names.items():
            if n is not None:
                yield int(tid), role, "main" if tid == p.name else n


def select(kind):
    def f(role, name):
        if kind == "all":
            return True
        if kind == "chromium":
            return role is not None and role.startswith("chromium")
        if kind == "top2":
            return (role, name) in TOP2
        if kind == "critical":
            return (role, name) in CRITICAL
        return False
    return f


class Booster(threading.Thread):
    def __init__(self, kind, ns, log):
        super().__init__(daemon=True)
        self.sel, self.ns, self.log = select(kind), ns, log
        self.done = threading.Event()
        self.touched = {}

    def run(self):
        while not self.done.is_set():
            for tid, role, name in threads():
                if tid not in self.touched and self.sel(role, name) and set_request(tid, self.ns):
                    self.touched[tid] = (role, name)
            self.done.wait(0.5)

    def stop(self):
        self.done.set()
        self.join()
        for tid in self.touched:
            set_request(tid, 0)
        with open(self.log, "a") as f:
            names = sorted({f"{r}/{n}" for r, n in self.touched.values()})
            f.write(f"{len(self.touched)} threads set to {self.ns} ns: {', '.join(names[:40])}"
                    f"{' ...' if len(names) > 40 else ''}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sets", nargs="+", choices=["none", "all", "chromium", "top2", "critical"])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--request-us", type=int, default=500)
    ap.add_argument("--warmup", type=float, default=10)
    ap.add_argument("--duration", type=float, default=30)
    ap.add_argument("--fish", type=int, default=1000)
    ap.add_argument("--load-cpus", type=int, default=os.cpu_count())
    ap.add_argument("--load-pct", type=int, default=100)
    ap.add_argument("--port", type=int, default=8123)
    ap.add_argument("--out", type=Path, default=HERE / "results")
    ap.add_argument("--vsync", action="store_true", help="render synced to the display")
    ap.add_argument("--refresh-hz", type=float, default=60, help="display refresh rate")
    a = ap.parse_args()
    if a.vsync:
        uncapped = aq.browser_cmd
        aq.browser_cmd = lambda url, profile: [x for x in uncapped(url, profile)
                                               if x not in ("--disable-gpu-vsync", "--disable-frame-rate-limit")]
    if os.geteuid() != 0:
        sys.exit("run with sudo (setting other users' threads needs root)")
    # runs interleaved: set order shuffled within each round
    order = []
    for r in range(1, a.runs + 1):
        s = a.sets[:]
        random.Random(r).shuffle(s)
        order += [(r, k) for k in s]
    print(f"{len(order)} runs, ~{len(order) * (a.warmup + a.duration + 12) / 60:.0f} min", flush=True)
    for r, kind in order:
        out = a.out / kind
        (out / "frames").mkdir(parents=True, exist_ok=True)
        log = out / "booster.log"
        b = Booster(kind, a.request_us * 1000, log) if kind != "none" else None
        if b:
            b.start()
        with tempfile.NamedTemporaryFile(suffix=".frames", delete=False) as f:
            frames = Path(f.name)
        try:
            aq.session(a, a.warmup + a.duration + 3, frames)
        finally:
            if b:
                b.stop()
        m, ft = aq.analyse(frames, a.warmup, a.duration)
        refresh = 1000 / a.refresh_hz                                       # ms per refresh
        m["refresh_ms"] = round(refresh, 3)
        m["missed_pct"] = 100 * sum(x > 1.5 * refresh for x in ft) / len(ft)
        m["vsync"] = int(a.vsync)
        frames.unlink()
        (out / "frames" / f"run{r}.txt").write_text("".join(f"{x:.3f}\n" for x in ft))
        new = not (out / "aquarium.csv").exists()
        with open(out / "aquarium.csv", "a", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["run", "timestamp", "request_us", *m])
            w.writerow([r, datetime.now().isoformat(timespec="seconds"), a.request_us, *m.values()])
        print(f"run {r} {kind:9} fps {m['fps_avg']:.1f}  1% low {m['low1_fps']:.1f}  "
              f"missed {m['missed_pct']:.2f}%", flush=True)
        if os.environ.get("SUDO_USER"):
            for p in [a.out, out, out / "frames", *out.rglob("*")]:
                os.system(f"chown {os.environ['SUDO_USER']}: '{p}'")
        time.sleep(3)


if __name__ == "__main__":
    main()
