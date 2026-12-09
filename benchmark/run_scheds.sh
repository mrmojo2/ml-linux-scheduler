#!/usr/bin/env bash
# Benchmark the kernel's default scheduler (EEVDF) and the burst scheduler
# with each slice policy, one after the other, with benchmark.py.
#
# Usage (from anywhere, as root):
#     sudo ./run_scheds.sh [--aquarium] [RUNS] [CONFIG ...]
#
#   --aquarium  run the WebGL Aquarium frame-rate benchmark (aquarium/run_aquarium.py)
#               instead of benchmark.py; results go to results/<config>/aquarium.csv
#               and the logs to aquarium_scheduler.log / aquarium_agent.log, so the
#               other benchmarks' files are left alone
#   RUNS     repetitions of every benchmark (default 3)
#   CONFIG   any of: eevdf burst_fixed burst_mlfq burst_mlfq_cap3
#            burst_table burst_table_cap3 (these also start the BurstNet agent)
#            burst_table_dry (agent runs but writes nothing: its overhead alone)
#            burst_table_only_<label> (BurstNet trained on one workload only,
#            ml/neural_net/models/only_<label>, e.g. burst_table_only_cpu-saturated)
#            burst_table_dl, burst_table_dl_only_<label> (the same models, but the
#            prediction sets only the deadline; every slice stays 3 ms: -p table_dl)
#            eevdf_burstnet, eevdf_burstnet_dry, eevdf_burstnet_only_<label>
#            (no sched_ext scheduler: Linux's EEVDF schedules, and the agent sets
#            each task's EEVDF request from BurstNet; needs scheds/burst_eevdf built)
#            eevdf_kmod, eevdf_kmod_dry, eevdf_kmod_cap (the same, but BurstNet runs
#            inside the kernel: scheds/burstnet_kmod; no agent, no tracer; _cap:
#            requests at most the default 2.8 ms)
#            eevdf_kmod_cap_only_<label> (capped, model trained on one workload only:
#            make -C scheds/burstnet_kmod MODEL=only_<label> first)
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
TRACE="$HERE/../scheds/burst_eevdf/bin/burst_trace"
KMOD="$HERE/../scheds/burstnet_kmod/burstnet.sh"
AGENT="$HERE/../ml/neural_net/agent.py"
AGENT_PY=${AGENT_PYTHON:-$HERE/../ml/.venv/bin/python}   # numpy with OpenBLAS
STATE=/sys/kernel/sched_ext/state
PY=${PYTHON:-python3}

AQUARIUM=0
if [[ ${1:-} == --aquarium ]]; then
	AQUARIUM=1
	shift
fi
RUNS=3
if [[ $# -gt 0 && $1 =~ ^[0-9]+$ ]]; then
	RUNS=$1
	shift
fi
CONFIGS=("$@")
[[ ${#CONFIGS[@]} -gt 0 ]] || CONFIGS=(eevdf burst_fixed burst_mlfq)

[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }
[[ -x $BURST ]] || { echo "build the scheduler first: make -C scheds/burst" >&2; exit 1; }
[[ -x $TRACE ]] || { echo "build the tracer first: make -C scheds/burst_eevdf" >&2; exit 1; }
[[ $(cat $STATE) == disabled ]] || {
	echo "a sched_ext scheduler is already loaded; stop it first" >&2; exit 1; }

cd "$HERE"
sched_pid=
agent_pid=
kmod_loaded=0
cleanup() {
	if ((kmod_loaded)); then
		rmmod burstnet 2>/dev/null || true
	fi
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
	# -q: no per-second statistics, except in aquarium mode, where the slice
	# and preemption statistics help to explain the frame rate
	local quiet=-q
	((AQUARIUM)) && quiet=
	"$BURST" $quiet "$@" >"$log" 2>&1 &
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

start_trace() {   # start_trace LOGFILE: burst_trace, for the eevdf_burstnet configs
	local log=$1
	"$TRACE" -i 5 >"$log" 2>&1 &
	sched_pid=$!
	for _ in $(seq 100); do
		grep -q "attached" "$log" && return 0
		kill -0 "$sched_pid" 2>/dev/null || break
		sleep 0.1
	done
	echo "burst_trace failed to start:" >&2
	cat "$log" >&2
	exit 1
}

start_kmod() {   # start_kmod LOGFILE [MODULE PARAMS...]: burstnet.ko + counter log
	local log=$1
	shift
	"$KMOD" load "$@" >"$log" 2>&1 || { cat "$log" >&2; exit 1; }
	kmod_loaded=1
	"$KMOD" log 5 >>"$log" 2>&1 &
	sched_pid=$!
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
	pre=; ((AQUARIUM)) && pre=aquarium_
	log="results/$cfg/${pre}scheduler.log"
	alog="results/$cfg/${pre}agent.log"
	summary="results/$cfg/${pre}summary.txt"
	case $cfg in
	eevdf)       : >"$log" ;;
	burst_fixed) start_burst "$log" -p fixed ;;
	burst_mlfq)  start_burst "$log" -p mlfq ;;
	burst_mlfq_cap3) start_burst "$log" -p mlfq -M 3000 ;;   # never longer than fixed
	burst_table) start_burst "$log" -p table; start_agent "$alog" ;;
	burst_table_dry) start_burst "$log" -p table; start_agent "$alog" --dry-run ;;
	burst_table_cap3) start_burst "$log" -p table -M 3000; start_agent "$alog" ;;
	burst_table_dl) start_burst "$log" -p table_dl; start_agent "$alog" ;;
	burst_table_dl_only_*)
		model="$HERE/../ml/neural_net/models/only_${cfg#burst_table_dl_only_}"
		[[ -f $model/table_spec.json ]] || { echo "no model at $model" >&2; exit 1; }
		start_burst "$log" -p table_dl; start_agent "$alog" --model "$model" ;;
	# BurstNet trained on ONE workload only (train.py --holdout-label <the other 7>),
	# to test whether a model generalises to workloads it never saw
	burst_table_only_*)
		model="$HERE/../ml/neural_net/models/only_${cfg#burst_table_only_}"
		[[ -f $model/table_spec.json ]] || { echo "no model at $model" >&2; exit 1; }
		start_burst "$log" -p table; start_agent "$alog" --model "$model" ;;
	# Linux's own EEVDF schedules; BurstNet only sets each task's EEVDF request
	# (sched_setattr). burst_trace records the task states, it schedules nothing.
	eevdf_burstnet) start_trace "$log"; start_agent "$alog" --eevdf ;;
	eevdf_burstnet_dry) start_trace "$log"; start_agent "$alog" --eevdf --dry-run ;;
	eevdf_kmod) start_kmod "$log" ;;
	eevdf_kmod_dry) start_kmod "$log" dry_run=1 ;;
	# requests can only get shorter than EEVDF's default 2.8 ms, never longer
	eevdf_kmod_cap) start_kmod "$log" max_us=2800 ;;
	# the same, with a model trained on ONE workload (build/<model>/burstnet.ko,
	# make -C scheds/burstnet_kmod MODEL=only_<label>)
	eevdf_kmod_cap_only_*)
		BURSTNET_MODEL=only_${cfg#eevdf_kmod_cap_only_} start_kmod "$log" max_us=2800 ;;
	eevdf_burstnet_only_*)
		model="$HERE/../ml/neural_net/models/only_${cfg#eevdf_burstnet_only_}"
		[[ -f $model/table_spec.json ]] || { echo "no model at $model" >&2; exit 1; }
		start_trace "$log"; start_agent "$alog" --eevdf --model "$model" ;;
	*) echo "unknown config: $cfg" >&2; exit 1 ;;
	esac

	if ((AQUARIUM)); then
		"$PY" aquarium/run_aquarium.py --name "$cfg" --runs "$RUNS" | tee "$summary"
	else
		"$PY" benchmark.py --name "$cfg" --runs "$RUNS"
	fi

	if [[ $cfg != eevdf ]]; then
		if [[ -n $agent_pid ]] && ! kill -0 "$agent_pid" 2>/dev/null; then
			echo "INVALID: the BurstNet agent died during the run" \
				| tee -a "$summary" >&2
			cat "$alog" >&2
		fi
		stop_agent
		if [[ $cfg == eevdf_* ]]; then
			if [[ $(cat $STATE) != disabled ]]; then
				echo "INVALID: a sched_ext scheduler was loaded during the run" \
					| tee -a "$summary" >&2
			fi
		elif [[ $(cat $STATE) != enabled ]]; then
			echo "INVALID: the scheduler was unloaded during the run" \
				| tee -a "$summary" >&2
			cat "$log" >&2
		fi
		stop_burst
		if ((kmod_loaded)); then
			if [[ ! -d /sys/module/burstnet ]]; then
				echo "INVALID: the burstnet module was gone after the run" | tee -a "$summary" >&2
			fi
			"$KMOD" stats >>"$log" 2>&1 || true
			"$KMOD" unload >>"$log" 2>&1
			kmod_loaded=0
		fi
	fi
done
echo "done: results in $HERE/results/"
