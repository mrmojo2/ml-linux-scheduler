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
