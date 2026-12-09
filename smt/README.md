# SMT-pairing scheduler (new approach, started 2026-12-09)

A different use of ML than BurstNet (`ml/`, `scheds/`, `benchmark/`, kept
unchanged for the report). Instead of predicting burst lengths, which EEVDF
already handles, the model supplies information EEVDF does not have: how
much two tasks slow each other down when they share one physical core's two
hyperthreads (caches, execution units, memory bandwidth).

Plan:
1. **Measure** (`measure_pairs.py`): every stressor alone and every pair on
   the two siblings of one core, with hardware counters. Gives true labels
   (measured slowdown) and the features the model will see (counters).
2. **Headroom** (`analyse_pairs.py`): for 8-job mixes on 4 cores, how much
   better is the best pairing than a random one? If small, stop here.
3. **Model**: predict slowdown(A next to B) from A's and B's counters.
4. **Agent**: every 100-500 ms choose the pairing of running tasks with the
   least predicted slowdown and apply it with `sched_setaffinity`, on plain
   EEVDF (no BPF, no kernel module).
5. **Benchmark** against EEVDF, random pinning and a hand rule (pair the most
   memory-bound task with the least), so a win can be credited to the model.

Hardware: Intel i5-8250U, 4 cores x 2 threads (siblings 0+4, 1+5, 2+6, 3+7),
one 6 MiB L3. No root needed for steps 1-2 (user-space counters).

```
python3 measure_pairs.py        # ~23 min, machine idle -> data/pairs.csv
python3 analyse_pairs.py
```

## Step 1-2 results (9 Dec 2026, 21:00-21:25, machine idle)

`data/pairs.csv` (180 runs: 12 stressors alone and all 78 pairs, 6 s each,
2 rounds in random order), `data/analysis_ipc.txt` (speed = instructions per
cycle; used) and `data/analysis_ops.txt` (stress-ng bogo ops/s; not used:
for vm, zlib and qsort an "op" is not a fixed amount of work, their solo
ops/s differed 27-58 % between rounds while their IPC differed 1-12 %).

- Sharing a core costs 9-54 % of a program's speed (median 29 %), depending on
  the partner: e.g. stream keeps 76 % next to branch but 53 % next to
  stream or cache; l1cache keeps 91 % next to branch but 48 % next to itself.
- Repeatable: median round-to-round difference of pairs 0.5 %.
- Headroom, random 8-job mixes on 4 cores: the best pairing gives +5.0 %
  total throughput over a random pairing on average (90th pct +8.2 %, max
  +14.4 %); +15 % over the worst one.
- Hand rules from solo counters (pair highest with lowest) get +1.1 % (LLC
  misses), +2.9 % (L1 misses), -0.4 % (IPC): a learned model has 2-4 points
  of room above the best simple rule. memcpy is the clearest case no single
  counter explains: no cache misses, yet it loses ~50 % next to anything.
- Caveat: these are oracle numbers from measured pairs; EEVDF's actual
  placement is not yet measured (it may be better or worse than random).

## Step 2b: EEVDF baseline (9 Dec 2026, 21:43-22:12, machine idle)

`measure_mixes.py` -> `data/mixes.csv`, `data/mixes.json` (mixes and
pairings), `data/analysis_mixes.txt`. 6 mixes of 8 single-threaded jobs on
the 8 hyperthreads, 20 s per run, 5 placements x 2 reps in random order.
Score = sum over jobs of instructions/s relative to running alone.

| placement vs unpinned EEVDF | mean | per mix |
|---|---|---|
| best pairing (from measured pairs) | +2.3 % | +1.9, +4.3, -0.4, +4.1, +1.8, +2.0 |
| hand rule (most + least L1 misses/instr) | +1.8 % | +0.2, +5.2, -1.7, +4.8, -0.1, +2.2 |
| random pairing | -0.3 % | -2.4, -2.7, -1.2, +0.8, -0.3, +4.0 |
| worst pairing | -6.5 % | -11.8, -12.8, -4.3, -3.9, -2.4, -3.8 |

- EEVDF places these jobs about as well as a random pinning (it does not
  know about SMT interference), so the headroom estimate of step 2 holds.
- But the real gain of the best pairing over EEVDF is small: +2.3 % on
  average (max +4.3 %), and the hand rule gets +1.8 % of it. A learned
  model can add at most ~0.5 points over the rule here: within noise.
- Mix 5: the predicted-best pairing lost to a random one (+2.0 vs +4.0 %):
  pair measurements at single-core turbo do not fully predict 8-thread runs.
- Clock frequency was the same across placements (2.25-2.46 GHz), so the
  differences are not thermal.
- With more jobs than threads (time-shared pairs, estimated from the pair
  table) the best-vs-random headroom grows only to +6.1 % (16 jobs) and
  +6.7 % (32 jobs).
