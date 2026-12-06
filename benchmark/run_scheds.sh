#!/usr/bin/env bash
# Benchmark the kernel's default scheduler (EEVDF) and the burst scheduler
# with each slice policy, one after the other, with benchmark.py.
#
# Usage (from anywhere, as root):
#     sudo ./run_scheds.sh [RUNS] [CONFIG ...]
#
#   RUNS     repetitions of every benchmark (default 3)
#   CONFIG   any of: eevdf burst_fixed burst_mlfq burst_mlfq_cap3
#            burst_table burst_table_cap3 (these also start the BurstNet agent)
#            burst_table_dry (agent runs but writes nothing: its overhead alone)
#            (default: eevdf burst_fixed burst_mlfq)
#
# Results go to results/<config>/ (CSV per benchmark + summary.txt). The
# scheduler's own log goes to results/<config>/scheduler.log.
#
# A sched_ext scheduler can be kicked out by the kernel (watchdog, error). The
# script checks that it was still loaded after the benchmarks; if not, that
# configuration's results are marked INVALID, because they would really be
# measurements of the default scheduler.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
BURST="$HERE/../scheds/burst/bin/burst"
AGENT="$HERE/../ml/neural_net/agent.py"
AGENT_PY=${AGENT_PYTHON:-$HERE/../ml/.venv/bin/python}   # numpy with OpenBLAS
STATE=/sys/kernel/sched_ext/state
PY=${PYTHON:-python3}

RUNS=3
if [[ $# -gt 0 && $1 =~ ^[0-9]+$ ]]; then
	RUNS=$1
	shift
fi
CONFIGS=("$@")
[[ ${#CONFIGS[@]} -gt 0 ]] || CONFIGS=(eevdf burst_fixed burst_mlfq)

[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }
[[ -x $BURST ]] || { echo "build the scheduler first: make -C scheds/burst" >&2; exit 1; }
[[ $(cat $STATE) == disabled ]] || {
	echo "a sched_ext scheduler is already loaded; stop it first" >&2; exit 1; }

cd "$HERE"
sched_pid=
agent_pid=
cleanup() {
	if [[ -n $agent_pid ]]; then
		kill -INT "$agent_pid" 2>/dev/null || true
		wait "$agent_pid" 2>/dev/null || true
	fi
	if [[ -n $sched_pid ]]; then
		kill -INT "$sched_pid" 2>/dev/null || true
		wait "$sched_pid" 2>/dev/null || true
	fi
	if [[ -n ${SUDO_USER:-} ]]; then
		chown -R "$SUDO_USER": results 2>/dev/null || true
	fi
}
trap cleanup EXIT

start_burst() {   # start_burst LOGFILE ARGS...
	local log=$1
	shift
	"$BURST" -q "$@" >"$log" 2>&1 &
	sched_pid=$!
	for _ in $(seq 100); do
		[[ $(cat $STATE) == enabled ]] && return 0
		kill -0 "$sched_pid" 2>/dev/null || break
		sleep 0.1
	done
	echo "burst scheduler failed to load:" >&2
	cat "$log" >&2
	exit 1
}

start_agent() {   # start_agent LOGFILE [AGENT ARGS...]
	local alog=$1
	shift
	"$AGENT_PY" "$AGENT" -i 5 "$@" >"$alog" 2>&1 &
	agent_pid=$!
	for _ in $(seq 100); do
		grep -q "agent running" "$alog" && return 0
		kill -0 "$agent_pid" 2>/dev/null || break
		sleep 0.1
	done
	echo "BurstNet agent failed to start:" >&2
	cat "$alog" >&2
	exit 1
}

stop_agent() {
	[[ -n $agent_pid ]] || return 0
	kill -INT "$agent_pid"
	wait "$agent_pid" || true
	agent_pid=
}

stop_burst() {
	kill -INT "$sched_pid"
	wait "$sched_pid" || true
	sched_pid=
}

for cfg in "${CONFIGS[@]}"; do
	echo "=== $cfg ($RUNS runs per benchmark) ==="
	mkdir -p "results/$cfg"
	log="results/$cfg/scheduler.log"
	case $cfg in
	eevdf)       : >"$log" ;;
	burst_fixed) start_burst "$log" -p fixed ;;
	burst_mlfq)  start_burst "$log" -p mlfq ;;
	burst_mlfq_cap3) start_burst "$log" -p mlfq -M 3000 ;;   # never longer than fixed
	burst_table) start_burst "$log" -p table; start_agent "results/$cfg/agent.log" ;;
	burst_table_dry) start_burst "$log" -p table; start_agent "results/$cfg/agent.log" --dry-run ;;
	burst_table_cap3) start_burst "$log" -p table -M 3000; start_agent "results/$cfg/agent.log" ;;
	*) echo "unknown config: $cfg" >&2; exit 1 ;;
	esac

	"$PY" benchmark.py --name "$cfg" --runs "$RUNS"

	if [[ $cfg != eevdf ]]; then
		if [[ -n $agent_pid ]] && ! kill -0 "$agent_pid" 2>/dev/null; then
			echo "INVALID: the BurstNet agent died during the run" \
				| tee -a "results/$cfg/summary.txt" >&2
			cat "results/$cfg/agent.log" >&2
		fi
		stop_agent
		if [[ $(cat $STATE) != enabled ]]; then
			echo "INVALID: the scheduler was unloaded during the run" \
				| tee -a "results/$cfg/summary.txt" >&2
			cat "$log" >&2
		fi
		stop_burst
	fi
done
echo "done: results in $HERE/results/"
