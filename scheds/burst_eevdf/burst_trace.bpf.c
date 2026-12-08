/* SPDX-License-Identifier: GPL-2.0 */
/*
 * burst_trace: BurstNet's inputs under the kernel's own scheduler (EEVDF).
 *
 * This is NOT a scheduler. It only watches the scheduler tracepoints and keeps
 * every task's burst history, exactly as scheds/burst/burst.bpf.c does in its
 * sched_ext callbacks, in the same task_state map layout (burst_table.h). The
 * BurstNet agent (agent.py --eevdf) reads it and sets each task's EEVDF
 * request with sched_setattr(sched_runtime), so the kernel's EEVDF, with its
 * eligibility rule and lag handling, does all the scheduling.
 *
 * Tracepoint  ->  sched_ext callback it stands in for (burst.bpf.c)
 *   sched_waking         who woke whom (same as burst.bpf.c)
 *   sched_wakeup(_new)   runnable after a sleep: start a burst
 *   sched_switch, next   running: the burst's CPU time starts counting
 *   sched_switch, prev   stopping: add the CPU time; still runnable means
 *                        preempted (a requeue), otherwise it blocked:
 *                        quiescent, the burst is complete
 *   sched_process_exit   exit_task: drop the task's entry
 * Kernel threads are skipped (the agent never changes them).
 */
#include <vmlinux.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>
#include "burst_table.h"

char _license[] SEC("license") = "GPL";

#define MAX_TASKS		32768
#define PF_KTHREAD		0x00200000
#define TASK_RUNNING		0x0000
#define TASK_UNINTERRUPTIBLE	0x0002
#define TASK_NOLOAD		0x0400

struct task_ctx {
	u64 run_start;		/* when it last started running (0 = not running) */
	u64 elapsed;		/* CPU time in the current burst */
	u64 last_stop;		/* when it last stopped running (0 = never) */
	u32 n_requeue;		/* times preempted in the current burst */
	bool in_burst;		/* between a wakeup and the block that ends it */
	bool is_new;		/* forked while tracing, no burst yet */
	bool waker_seen;
	bool waker_same_tgid;
	bool waker_idle;
	struct task_state st;
};

struct {
	__uint(type, BPF_MAP_TYPE_TASK_STORAGE);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__type(key, int);
	__type(value, struct task_ctx);
} task_ctxs SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__uint(max_entries, MAX_TASKS);
	__type(key, u32);			/* thread id */
	__type(value, struct task_state);
} task_state SEC(".maps");

__u64 nr_bursts, nr_wakeups, nr_requeues;

static struct task_ctx *ctx_of(struct task_struct *p, bool create)
{
	if (p->flags & PF_KTHREAD)
		return NULL;
	return bpf_task_storage_get(&task_ctxs, p, 0,
				    create ? BPF_LOCAL_STORAGE_GET_F_CREATE : 0);
}

static void export_state(struct task_struct *p, struct task_ctx *tctx)
{
	u32 pid = p->pid;

	tctx->st.seq++;
	tctx->st.start_time = p->start_time;
	tctx->st.tgid = p->tgid;
	tctx->st.prio = p->prio;
	tctx->st.policy = p->policy;
	bpf_map_update_elem(&task_state, &pid, &tctx->st, BPF_ANY);
}

/* y += alpha * (x - y), alpha = 2^-shift (same as burst.bpf.c) */
static u64 ewma(u64 y, u64 x, u32 shift)
{
	return (u64)((s64)y + ((s64)x - (s64)y) / (1LL << shift));
}

/* A new burst starts (burst.bpf.c: burst_runnable after a sleep). */
static void start_burst(struct task_struct *p, struct task_ctx *tctx, u64 now)
{
	tctx->in_burst = true;
	tctx->elapsed = 0;
	tctx->n_requeue = 0;
	tctx->st.has_sleep = tctx->last_stop != 0;
	tctx->st.sleep_ns = tctx->st.has_sleep ? now - tctx->last_stop : 0;
	tctx->st.is_new = tctx->is_new;
	tctx->st.has_waker = tctx->waker_seen;
	tctx->st.waker_same_tgid = tctx->waker_seen && tctx->waker_same_tgid;
	tctx->st.waker_idle = tctx->waker_seen && tctx->waker_idle;
	tctx->waker_seen = false;
	__sync_fetch_and_add(&nr_wakeups, 1);
	export_state(p, tctx);
}

/* The task blocked: its burst is complete (burst.bpf.c: burst_quiescent). */
static void end_burst(struct task_struct *p, struct task_ctx *tctx, u32 state)
{
	struct task_state *st = &tctx->st;
	u64 b = tctx->elapsed, dev;
	u32 pre = tctx->n_requeue > 0 ? EWMA_PREEMPTED_ONE : 0;

	tctx->in_burst = false;
	if (st->hist_n == 0) {
		st->ewma_fast = b;
		st->ewma_slow = b;
		st->ewma_preempted = pre;
	} else {
		dev = b > st->ewma_slow ? b - st->ewma_slow : st->ewma_slow - b;
		st->ewma_absdev = st->has_absdev ? ewma(st->ewma_absdev, dev, 3) : dev;
		st->has_absdev = 1;
		st->ewma_fast = ewma(st->ewma_fast, b, 1);
		st->ewma_slow = ewma(st->ewma_slow, b, 3);
		st->ewma_preempted = ewma(st->ewma_preempted, pre, 3);
	}
	if (st->has_sleep) {
		st->ewma_sleep = st->has_ewma_sleep ? ewma(st->ewma_sleep, st->sleep_ns, 3)
						    : st->sleep_ns;
		st->has_ewma_sleep = 1;
	}
	st->prev_ns[2] = st->prev_ns[1];
	st->prev_ns[1] = st->prev_ns[0];
	st->prev_ns[0] = b;
	st->prev_block_io = (state & TASK_UNINTERRUPTIBLE) && !(state & TASK_NOLOAD);
	st->hist_n++;
	tctx->is_new = false;
	__sync_fetch_and_add(&nr_bursts, 1);
	export_state(p, tctx);
}

SEC("tp_btf/sched_waking")
int BPF_PROG(bt_waking, struct task_struct *p)
{
	struct task_struct *cur = bpf_get_current_task_btf();
	struct task_ctx *tctx = ctx_of(p, true);

	if (!tctx)
		return 0;
	tctx->waker_seen = true;
	tctx->waker_same_tgid = cur->tgid == p->tgid;
	tctx->waker_idle = cur->pid == 0;
	return 0;
}

SEC("tp_btf/sched_wakeup")
int BPF_PROG(bt_wakeup, struct task_struct *p)
{
	struct task_ctx *tctx = ctx_of(p, true);

	if (tctx && !tctx->in_burst)
		start_burst(p, tctx, bpf_ktime_get_ns());
	return 0;
}

SEC("tp_btf/sched_wakeup_new")
int BPF_PROG(bt_wakeup_new, struct task_struct *p)
{
	struct task_ctx *tctx = ctx_of(p, true);

	if (tctx && !tctx->in_burst) {
		tctx->is_new = true;
		start_burst(p, tctx, bpf_ktime_get_ns());
	}
	return 0;
}

SEC("tp_btf/sched_switch")
int BPF_PROG(bt_switch, bool preempt, struct task_struct *prev,
	     struct task_struct *next, unsigned int prev_state)
{
	u64 now = bpf_ktime_get_ns();
	struct task_ctx *tctx;

	tctx = ctx_of(prev, false);
	if (tctx && tctx->run_start) {
		tctx->elapsed += now - tctx->run_start;
		tctx->run_start = 0;
		tctx->last_stop = now;
		if (prev_state == TASK_RUNNING) {	/* preempted, still runnable */
			tctx->n_requeue++;
			__sync_fetch_and_add(&nr_requeues, 1);
		} else if (tctx->in_burst) {
			end_burst(prev, tctx, prev_state);
		}
	}

	tctx = ctx_of(next, true);
	if (tctx) {
		/* already running when tracing started: start its burst here */
		if (!tctx->in_burst)
			start_burst(next, tctx, now);
		tctx->run_start = now;
	}
	return 0;
}

SEC("tp_btf/sched_process_exit")
int BPF_PROG(bt_exit, struct task_struct *p)
{
	u32 pid = p->pid;

	bpf_map_delete_elem(&task_state, &pid);
	return 0;
}
