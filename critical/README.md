# Learning which threads matter (option 2, started 2026-12-10)

BurstNet (`ml/`, `scheds/`, `benchmark/`) and the SMT study (`smt/`) are kept
unchanged. Here the network does not predict burst lengths: it learns which
threads a user-visible result depends on, and only those threads are favoured
(a short EEVDF request); every other thread keeps Linux's default.

Section 8 of `benchmark/EXPERIMENTS.md` motivates it: shortening the request
of *every* task improved the aquarium's worst frames (1 % low fps +7-10 %) but
cost 2-5 % average fps.

Plan:
1. **Capture** (`capture.py`, sudo): scheduler trace (procwatch) and every
   frame's time on the same clock, aquarium + 8 busy CPU workers.
2. **Label**: a thread is *critical* if its scheduling delays are followed by
   slow frames (measured cause and effect, not a guess).
3. **Classifier**: predict "critical" from scheduling behaviour alone (wake
   patterns, who wakes whom, run lengths, periodicity), so it needs nothing
   from the app at run time.
4. **Policy**: short EEVDF request for predicted-critical threads only.
5. **Benchmark** against: EEVDF; shortening every task (section 8); shortening
   Chromium by process name; scx_lavd (hand-written criticality heuristic).
6. Later: more apps (video, a server), test on an app never trained on.

```
sudo python3 capture.py --name aq_load8_a --hold 60
```

## Step 2b: intervention test (10 Dec 2026, 15:25-15:37)

`sudo python3 bench.py --runs 3 none all chromium top2 critical` -> `results/`.
Aquarium, 1000 fish, 8 CPU hogs; the chosen threads get a 0.5 ms EEVDF
request; 3 runs per set, sets shuffled within each round. Mean [min-max].

| set | threads set | fps | 1 % low fps | p99 frame time |
|---|---|---|---|---|
| none (EEVDF) | 0 | **98.4** [97.0-100.1] | 49.6 [49.0-50.8] | 20.2 ms |
| all | ~690 | 92.8 [92.5-93.2] | 50.3 [49.0-52.4] | 19.9 ms |
| chromium (by name) | ~150 | 93.4 [92.8-93.8] | 51.4 [50.1-52.6] | 19.5 ms |
| top2 (renderer + GPU main) | 5 | 93.0 [92.0-94.0] | 47.5 [46.5-48.5] | 21.1 ms |
| critical (labelled set) | 15 | 95.5 [94.5-96.4] | **52.4** [52.1-52.7] | **19.1 ms** |

(kwin_wayland was in the critical set but is not changed: it already runs
SCHED_RR, which is also why it waits only 0.02 ms per frame.)

- The labelled critical set is the best boosted set on every measure: worst
  frames +5.6 % (1 % low, range not overlapping plain EEVDF's), p99 frame time
  -5.3 %, and the smallest average-fps cost (-2.9 %, vs -5 to -6 % for boosting
  everything or all of Chromium).
- Boosting only the two strongest threads (top2) makes the worst frames
  *worse* (-4.2 %): the main threads then wait for their helper threads (IO,
  compositor, GPU driver thread), which were not boosted. The critical set is
  a pipeline, and the correlation ranking alone does not show where it ends.
- Every boosted set lowers average fps. Possible cause: a 0.5 ms request also
  makes the boosted threads give up the CPU sooner (more switches); to test
  with longer requests (1-2 ms).

## Step 2c: request length (10 Dec 2026, 15:45-15:49)

`sudo python3 bench.py --runs 3 --request-us 1500 --out results_req1500 none critical`

| critical set, request | vs EEVDF in the same sitting: fps | 1 % low fps | p99 frame time |
|---|---|---|---|
| 0.5 ms (`results/`) | 95.5 vs 98.4: -2.9 % | 52.4 vs 49.6: **+5.6 %** (no overlap) | -5.3 % |
| 1.5 ms (`results_req1500/`) | 96.4 vs 97.8: -1.4 % | 49.8 vs 48.3: +3.1 % (ranges overlap) | -3.0 % |

A longer request halves the average-fps cost but also roughly halves the
tail gain, and the 1.5 ms tail gain is within run-to-run spread. The request
length is a trade-off dial, not a free win: boosting the critical threads
moves frame rate from the average to the worst frames.

Frames slower than one 60 Hz refresh (16.7 ms) and than 25 ms, from the same
runs (`results*/<set>/frames/`):

| set | > 16.7 ms | > 25 ms |
|---|---|---|
| none, 0.5 ms sitting | 4.92 % [4.27-5.78] | 0.17 % |
| all | 3.56 % | 0.58 % |
| chromium | 3.58 % | 0.27 % |
| top2 | 5.09 % | 0.53 % |
| critical 0.5 ms | **3.02 %** [2.59-3.24] | 0.32 % |
| none, 1.5 ms sitting | 5.72 % | 0.21 % |
| critical 1.5 ms | 3.53 % | 0.35 % |

Boosting the critical set cuts frames that would miss a 60 Hz refresh by
~39 % (both request lengths), more than any other set, but the rare very slow
frames (> 25 ms) roughly double (every boosted set shows this). Caveat: the
benchmark renders without vsync; a 60 Hz run must confirm what a user sees.

## Step 2d: 60 Hz check (10 Dec 2026, 16:00-16:09)

`sudo python3 bench.py --runs 3 --vsync --out results_vsync none all chromium critical`
(Chromium synced to the 60 Hz display; otherwise as before.)

| set | fps | 1 % low fps | missed a refresh |
|---|---|---|---|
| none (EEVDF) | 59.9 | 59.5 | 0.02 % [0.00-0.06] |
| all | 60.0 | 59.5 | 0.04 % |
| chromium | 59.9 | 59.5 | 0.06 % |
| critical | 60.0 | 59.5 | 0.07 % [0.00-0.17] |

At 60 Hz plain EEVDF already misses only ~1 frame in 5,000: nothing to
improve, and the sets do not differ. The "-39 % frames > 16.7 ms" of step 2c
does not carry over: uncapped, the browser renders ~96 fps and every
scheduling delay lengthens a frame; synced, it needs only 60 frames a second
and the spare time absorbs the delays. With 1000 fish and 8 hogs this
scenario has no user-visible problem for a scheduler to solve; a heavier
scene (more fish, so the browser can barely reach 60 fps) is needed before
the critical-thread boost can show anything a user would see.

## Step 2e: load calibration at 60 Hz (10 Dec 2026)

`bench.py --runs 1 --vsync --fish N --warmup 5 --duration 20 none` with 8 hogs
(`results_cal/`). Frames longer than 1.5 x 16.7 ms (a missed refresh):
3000 fish 13.3 % (median frame 16.7 ms, 53 fps); 6000 fish 71 % (median
33 ms, 35 fps); 10000 fish 97 % (median 50 ms, 23 fps). The missed_pct
printed for 6000 and 10000 fish was wrong (it measured against the median
frame); bench.py now always uses the display refresh (--refresh-hz, 60).
3000 fish is the useful load: the browser just reaches 60 fps and misses
13 % of refreshes under EEVDF.
