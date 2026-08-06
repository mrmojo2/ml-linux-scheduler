#this is a reference to the benchmark commands that will be used and is not for running

# 1. Oversubscription + partial load — forces real scheduling decisions
sudo perf stat -e context-switches,cpu-migrations,cache-misses,cache-references \
  stress-ng --cpu 16 --cpu-load 60 --timeout 30s
#            ^ 16 workers on 8 cores, each wanting 60% — contention without saturation

# 2. Cache-sensitive workload — makes migration cost visible
sudo perf stat -e context-switches,cpu-migrations,cache-misses,cache-references \
  stress-ng --matrix 8 --timeout 30s

# 3. Wakeup/scheduling latency directly — this is the metric FIFO should look worst on
schbench -m 2 -t 8 -r 30
#         ^ reports p50/p99/p99.9 wakeup latency — FIFO has no idle-CPU-picking, no
#           priority, so its tail latency under mixed load should be visibly worse

# 4. Mixed workload — some latency-sensitive (bursty), some throughput-bound
stress-ng --cpu 4 --cpu-load 90 --io 4 --timeout 30s &
schbench -m 1 -t 4 -r 30
