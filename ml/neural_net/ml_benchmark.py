#!/usr/bin/env python3
"""
Benchmark inference latency of TimeSliceNet properly:
- warm-up runs excluded from measurement (JIT/allocator/cache warm-up)
- many repetitions to get a real distribution, not one noisy sample
- reports mean, median, std, and p95/p99 tail latency

Usage:
    python3 benchmark.py [path/to/timeslice.pt] [--iters 10000] [--warmup 200]
"""

import argparse
import json
import statistics
import time
import torch


def load_model(path: str, device: torch.device):
    model = torch.jit.load(path, map_location=device)
    model.eval()
    return model


def benchmark(model, device, iters: int, warmup: int):
    # Fixed dummy input — we're measuring inference cost, not data-dependent branching
    # (a tiny MLP like this has none anyway, so any valid input works)
    x = torch.tensor([[0.5, 0.5]], dtype=torch.float32, device=device)

    # --- warm-up (discarded) ---
    with torch.no_grad():
        for _ in range(warmup):
            _ = model(x)
            if device.type == "cuda":
                torch.cuda.synchronize()

    # --- measured runs ---
    timings_ns = []
    with torch.no_grad():
        for _ in range(iters):
            start = time.perf_counter_ns()
            _ = model(x)
            if device.type == "cuda":
                torch.cuda.synchronize()
            end = time.perf_counter_ns()
            timings_ns.append(end - start)

    return timings_ns


def report(timings_ns):
    timings_us = sorted(t / 1000 for t in timings_ns)
    n = len(timings_us)

    mean = statistics.mean(timings_us)
    median = statistics.median(timings_us)
    stdev = statistics.stdev(timings_us) if n > 1 else 0.0
    p95 = timings_us[int(n * 0.95)]
    p99 = timings_us[int(n * 0.99)]
    minimum = timings_us[0]
    maximum = timings_us[-1]

    print(f"\nSamples          : {n}")
    print(f"Mean             : {mean:.3f} us")
    print(f"Median (p50)     : {median:.3f} us")
    print(f"Std dev          : {stdev:.3f} us")
    print(f"Min / Max        : {minimum:.3f} us / {maximum:.3f} us")
    print(f"p95              : {p95:.3f} us")
    print(f"p99              : {p99:.3f} us")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model_path", nargs="?", default="timeslice.pt")
    parser.add_argument("--iters", type=int, default=10_000)
    parser.add_argument("--warmup", type=int, default=200)
    args = parser.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}")

    model = load_model(args.model_path, device)
    print(f"Loaded {args.model_path}, running {args.warmup} warm-up + {args.iters} measured iterations...")

    timings_ns = benchmark(model, device, args.iters, args.warmup)
    report(timings_ns)


if __name__ == "__main__":
    main()
