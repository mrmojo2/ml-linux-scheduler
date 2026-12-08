/* SPDX-License-Identifier: GPL-2.0 */
/*
 * burst: an EEVDF-like sched_ext scheduler with a pluggable time-slice policy.
 *
 * Ordering (EEVDF-like):
 *   Every task has a weighted virtual runtime (vruntime): CPU time divided by
 *   its weight (nice 0 = 100), so a nice -5 task's vruntime grows ~3x slower.
 *   When a task is enqueued it asks for a SLICE, and gets a virtual deadline
 *       deadline = vruntime + slice * 100 / weight
 *   Every CPU has its own queue ordered by deadline (like EEVDF's per-CPU
 *   run queues); a CPU runs the earliest deadline in its queue. So a task
 *   asking for a short slice is served sooner, a task asking for a long one
 *   runs longer when it runs but waits more. Over time everyone gets CPU in
 *   proportion to weight.
 *
 *   Placement: a task stays on its CPU (warm cache). A woken task goes to its
 *   previous CPU if it can preempt the task running there (earlier deadline);
 *   otherwise to the CPU whose running task has the latest deadline, if it
 *   can preempt that one; otherwise it queues on its previous CPU. A task
 *   that would wait behind others goes to an idle CPU if there is one, and a
 *   CPU whose queue is empty steals from the longest queue.
 *
 *   Differences from the kernel's EEVDF: no eligibility test (lag >= 0);
 *   sleepers are given at most lag_max_ns of credit when they wake (vruntime
 *   is clamped); simpler load balancing (stealing when idle only).
 *
 * Slice policy (the part this project replaces with a learned model):
 *   fixed  - every enqueue asks for slice_ns, 3 ms (close to EEVDF's uniform default
 *            request: se.slice = 2.8 ms for every task on the test machine)
 *   mlfq   - predict the remaining burst, and ask for that (clamped):
 *              at a wakeup:  EWMA (1/8) of the task's previous bursts
 *              at a requeue: the time already run in this burst ("a task that
 *                            has run long will keep running")
 *   table  - BurstNet's prediction of the remaining burst (clamped), looked up
 *            in a per-task table that the userspace agent writes every few
 *            ms (see burst_table.h for the layout). BPF only computes the cell
 *            index from exact values at the enqueue: sleep length or elapsed
 *            time, requeue count, runqueue length. Tasks without a table use
 *            the agent's global fallback table; with no agent, slice_ns.
 *   table_dl - the same prediction, but it only sets the ORDER: the deadline
 *            is vruntime + prediction, while every task runs for the fixed
 *            slice_ns. A wrong prediction then only moves a task in the queue;
 *            it can never hand a task a long, unpreemptible stretch of CPU.
 *            (The idea of scx_rustland's AI branch, which adds a predicted
 *            run time to the deadline and keeps short fixed slices.)
 *
 * The REQUEST (what the policy asks for) sets the deadline; the SLICE is what
 * the task may then run for. They are the same except in table_dl.
 *
 * Burst bookkeeping (same definitions as the training data): a burst is the
 * CPU time from a wakeup until the task blocks again; a requeue is an enqueue
 * of a task that was preempted while still runnable. In table mode BPF also
 * keeps each task's burst history (ml/neural_net/features.py definitions)
 * and exports it to the task_state map for the agent.
 */
#include <vmlinux.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>
#include <scx/common.bpf.h>
#include "burst_table.h"

char _license[] SEC("license") = "GPL";

#define MAX_CPUS	1024
#define NICE0_WEIGHT	100

enum slice_policy {
	POLICY_FIXED	= 0,
	POLICY_MLFQ	= 1,
	POLICY_TABLE	= 2,
	POLICY_TABLE_DL	= 3,	/* BurstNet sets the deadline only; the slice stays fixed */
};
#define TABLE_POLICY	(policy == POLICY_TABLE || policy == POLICY_TABLE_DL)

#define TASK_UNINTERRUPTIBLE	0x0002
#define TASK_NOLOAD		0x0400
#define MAX_TASKS		32768

/* set by the loader before the program is loaded */
const volatile u32 policy	  = POLICY_FIXED;
const volatile u64 slice_ns	  = 3000000ULL;	   /* fixed slice; mlfq: no history yet */
const volatile u64 slice_min_ns	  = 250000ULL;	   /* mlfq clamp */
const volatile u64 slice_max_ns	  = 12000000ULL;
const volatile u64 lag_max_ns	  = 6000000ULL;	   /* max wakeup credit (nice-0 ns) */
const volatile bool wakeup_preempt = true;

UEI_DEFINE(uei);

/* Roughly the vruntime of the tasks currently running: new and waking tasks
 * are placed relative to it. */
static u64 vtime_now;

struct task_ctx {
	u64 vruntime;
	u64 deadline;
	u64 run_start;		/* when it last started running */
	u64 elapsed;		/* CPU time in the current burst */
	u64 last_stop;		/* when it last stopped running (0 = never) */
	u32 n_requeue;		/* times preempted in the current burst */
	bool slept;		/* last left the runqueue by blocking */
	bool woken;		/* woken up and has not run since */
	bool is_new;		/* forked while the scheduler was loaded, no burst yet */
	/* from the sched_waking of the pending wakeup */
	bool waker_seen;
	bool waker_same_tgid;
	bool waker_idle;
	/* wakeup context + burst history, exported to task_state */
	struct task_state st;
};

struct {
	__uint(type, BPF_MAP_TYPE_TASK_STORAGE);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__type(key, int);
	__type(value, struct task_ctx);
} task_ctxs SEC(".maps");

/* deadline of the task running on each CPU, 0 if none */
struct {
	__uint(type, BPF_MAP_TYPE_ARRAY);
	__uint(max_entries, MAX_CPUS);
	__type(key, u32);
	__type(value, u64);
} cpu_deadline SEC(".maps");

/* table mode: what the agent reads, and what it writes */
struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__uint(max_entries, MAX_TASKS);
	__type(key, u32);			/* thread id */
	__type(value, struct task_state);
} task_state SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__uint(max_entries, MAX_TASKS);
	__type(key, u32);			/* thread id */
	__type(value, struct pred_table);
} pred_tables SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_ARRAY);
	__uint(max_entries, 1);
	__type(key, u32);
	__type(value, struct table_cfg);
} table_cfg SEC(".maps");

/* statistics, read by the loader */
u64 nr_wakeups, nr_requeues, nr_direct, nr_preempt_kicks, nr_steals, nr_idle_kicks;
u64 nr_tbl_task, nr_tbl_fallback, nr_tbl_none;
u64 sum_slice_wakeup, sum_slice_requeue;

static __always_inline void stat_add(u64 *v, u64 n)
{
	__sync_fetch_and_add(v, n);
}

static struct task_ctx *lookup_task_ctx(struct task_struct *p)
{
	return bpf_task_storage_get(&task_ctxs, p, 0, 0);
}

static u64 to_virtual(u64 ns, struct task_struct *p)
{
	u32 w = p->scx.weight ?: 1;

	return ns * NICE0_WEIGHT / w;
}

static u64 clamp_slice(u64 ns)
{
	if (ns < slice_min_ns)
		return slice_min_ns;
	if (ns > slice_max_ns)
		return slice_max_ns;
	return ns;
}

static u64 running_deadline(u32 cpu)
{
	u64 *dl = bpf_map_lookup_elem(&cpu_deadline, &cpu);

	return dl ? *dl : 0;
}

/* runnable tasks on a CPU: its queue plus the one running */
static u64 cpu_nr_running(s32 cpu)
{
	s32 n = scx_bpf_dsq_nr_queued(cpu);
	u64 nr = n > 0 ? n : 0;

	if (cpu >= 0 && cpu < MAX_CPUS && running_deadline(cpu))
		nr++;
	return nr;
}

/* floor(log2(v)), v >= 1 */
static u32 ilog2_u64(u64 v)
{
	u32 r = 0;

	if (v >> 32) { v >>= 32; r += 32; }
	if (v >> 16) { v >>= 16; r += 16; }
	if (v >> 8)  { v >>= 8;  r += 8; }
	if (v >> 4)  { v >>= 4;  r += 4; }
	if (v >> 2)  { v >>= 2;  r += 2; }
	if (v >> 1)  r += 1;
	return r;
}

/* L(x) = floor(log2(1 + x)) */
static u32 l1p(u64 x)
{
	return ilog2_u64(x + 1);
}

static u32 tbl_bucket(u64 ns)
{
	u32 l = l1p(ns);

	if (l < TBL_LO)
		return 0;
	l = (l - TBL_LO) / TBL_WIDTH;
	return l < TBL_NB - 1 ? l : TBL_NB - 1;
}

/* Cell of the prediction table for this enqueue (layout: burst_table.h). */
static u32 table_index(struct task_ctx *tctx, bool wakeup, bool has_sleep,
		       u64 sleep_ns, u64 nr, struct table_cfg *cfg)
{
	u32 nrb = l1p(nr), e, s;
	s32 off;

	if (nrb > TBL_NR_BINS - 1)
		nrb = TBL_NR_BINS - 1;
	if (wakeup) {
		s = has_sleep ? 1 + tbl_bucket(sleep_ns) : 0;
		return s * TBL_NR_BINS + nrb;
	}
	e = tbl_bucket(tctx->elapsed);
	if (e >= TBL_NB)
		e = TBL_NB - 1;
	off = (s32)l1p(tctx->n_requeue) - cfg->nreq_base[e];
	if (off < -TBL_NREQ_R)
		off = -TBL_NREQ_R;
	if (off > TBL_NREQ_R)
		off = TBL_NREQ_R;
	return TBL_WAKE_ENTRIES + (e * TBL_NREQ_BINS + (off + TBL_NREQ_R)) * TBL_NR_BINS + nrb;
}

/* BurstNet's predicted remaining burst for this enqueue, 0 if none. */
static u64 table_lookup(struct task_struct *p, struct task_ctx *tctx, bool wakeup, s32 cpu)
{
	struct table_cfg *cfg;
	struct pred_table *t;
	bool has_sleep;
	u64 sleep_ns;
	u32 key = 0, pid = p->pid, idx;
	u64 pred = 0;

	cfg = bpf_map_lookup_elem(&table_cfg, &key);
	if (!cfg || !cfg->ready) {
		stat_add(&nr_tbl_none, 1);
		return 0;
	}
	if (wakeup && tctx->slept) {
		/* before ops.runnable (idle-CPU fast path): sleep not committed yet */
		has_sleep = tctx->last_stop != 0;
		sleep_ns = has_sleep ? scx_bpf_now() - tctx->last_stop : 0;
	} else {
		has_sleep = tctx->st.has_sleep;
		sleep_ns = tctx->st.sleep_ns;
	}
	idx = table_index(tctx, wakeup, has_sleep, sleep_ns, cpu_nr_running(cpu), cfg);
	if (idx >= TBL_ENTRIES)
		return 0;

	t = bpf_map_lookup_elem(&pred_tables, &pid);
	if (t && t->start_time == p->start_time)
		pred = t->pred_ns[idx];
	if (pred) {
		stat_add(&nr_tbl_task, 1);
		return pred;
	}
	pred = cfg->fallback_ns[idx];
	stat_add(pred ? &nr_tbl_fallback : &nr_tbl_none, 1);
	return pred;
}

/* The slice policy: how much CPU this enqueue asks for (the request). */
static u64 choose_request(struct task_struct *p, struct task_ctx *tctx, bool wakeup, s32 cpu)
{
	u64 pred;

	switch (policy) {
	case POLICY_MLFQ:
		if (!wakeup)
			return clamp_slice(tctx->elapsed);
		return tctx->st.hist_n ? clamp_slice(tctx->st.ewma_slow) : slice_ns;
	case POLICY_TABLE:
	case POLICY_TABLE_DL:
		pred = table_lookup(p, tctx, wakeup, cpu);
		return pred ? clamp_slice(pred) : slice_ns;
	default:
		return slice_ns;
	}
}

/* Set the virtual deadline for an enqueue from its request; return the slice. */
static u64 prepare_enqueue(struct task_struct *p, struct task_ctx *tctx, bool wakeup, s32 cpu)
{
	u64 req = choose_request(p, tctx, wakeup, cpu);
	u64 slice = policy == POLICY_TABLE_DL ? slice_ns : req;

	/* limit the credit a task can bank by sleeping */
	if (wakeup && vtime_now > lag_max_ns &&
	    time_before(tctx->vruntime, vtime_now - lag_max_ns))
		tctx->vruntime = vtime_now - lag_max_ns;

	tctx->deadline = tctx->vruntime + to_virtual(req, p);
	/* statistics: the request (equal to the slice except in table_dl) */
	if (wakeup) {
		stat_add(&nr_wakeups, 1);
		stat_add(&sum_slice_wakeup, req);
	} else {
		stat_add(&nr_requeues, 1);
		stat_add(&sum_slice_requeue, req);
	}
	return slice;
}

/*
 * Queue for a woken task with this deadline, and whether to preempt that CPU:
 * its previous CPU if it can preempt the task running there; otherwise the
 * allowed CPU whose running task has the latest deadline, if it can preempt
 * that one; otherwise its previous CPU, without preempting.
 */
static s32 wakeup_target(struct task_struct *p, s32 prev, u64 deadline, bool *preempt)
{
	u64 dl, worst = 0;
	s32 victim = -1;
	u32 cpu;

	*preempt = false;
	if (!wakeup_preempt)
		return prev;
	dl = running_deadline(prev);
	if (dl && time_before(deadline, dl)) {
		*preempt = true;
		return prev;
	}
	bpf_for(cpu, 0, scx_bpf_nr_cpu_ids()) {
		if (cpu >= MAX_CPUS)
			break;
		if (!bpf_cpumask_test_cpu(cpu, p->cpus_ptr))
			continue;
		dl = running_deadline(cpu);
		if (dl > worst) {
			worst = dl;
			victim = cpu;
		}
	}
	if (victim >= 0 && time_before(deadline, worst)) {
		*preempt = true;
		return victim;
	}
	return prev;
}

s32 BPF_STRUCT_OPS(burst_select_cpu, struct task_struct *p, s32 prev_cpu, u64 wake_flags)
{
	bool is_idle = false;
	s32 cpu;

	cpu = scx_bpf_select_cpu_dfl(p, prev_cpu, wake_flags, &is_idle);
	if (is_idle) {
		struct task_ctx *tctx = lookup_task_ctx(p);

		/* an idle CPU: run there right away, skipping the shared queue */
		if (tctx) {
			u64 slice = prepare_enqueue(p, tctx, true, cpu);

			scx_bpf_dsq_insert(p, SCX_DSQ_LOCAL, slice, 0);
			stat_add(&nr_direct, 1);
		}
	}
	return cpu;
}

void BPF_STRUCT_OPS(burst_enqueue, struct task_struct *p, u64 enq_flags)
{
	struct task_ctx *tctx = lookup_task_ctx(p);
	s32 cpu = scx_bpf_task_cpu(p);
	bool wakeup, preempt = false;
	u64 slice;

	/* its CPU may no longer be allowed (affinity changed) */
	if (!bpf_cpumask_test_cpu(cpu, p->cpus_ptr)) {
		cpu = scx_bpf_pick_any_cpu(p->cpus_ptr, 0);
		if (cpu < 0)
			cpu = 0;
	}
	if (!tctx) {
		scx_bpf_dsq_insert_vtime(p, cpu, slice_ns, vtime_now, enq_flags);
		return;
	}
	wakeup = tctx->woken;
	slice = prepare_enqueue(p, tctx, wakeup, cpu);
	if (wakeup)
		cpu = wakeup_target(p, cpu, tctx->deadline, &preempt);
	/* about to wait behind others while some CPU idles: go there instead */
	if (!preempt && scx_bpf_dsq_nr_queued(cpu) > 0) {
		s32 idle = scx_bpf_pick_idle_cpu(p->cpus_ptr, 0);

		if (idle >= 0) {
			scx_bpf_dsq_insert_vtime(p, idle, slice, tctx->deadline, enq_flags);
			scx_bpf_kick_cpu(idle, SCX_KICK_IDLE);
			stat_add(&nr_idle_kicks, 1);
			return;
		}
	}
	scx_bpf_dsq_insert_vtime(p, cpu, slice, tctx->deadline, enq_flags);
	if (preempt) {
		scx_bpf_kick_cpu(cpu, SCX_KICK_PREEMPT);
		stat_add(&nr_preempt_kicks, 1);
	}
}

void BPF_STRUCT_OPS(burst_dispatch, s32 cpu, struct task_struct *prev)
{
	s32 most = 0, victim = -1;
	u32 i;

	if (scx_bpf_dsq_move_to_local(cpu))
		return;
	/* own queue empty: steal from the longest queue */
	bpf_for(i, 0, scx_bpf_nr_cpu_ids()) {
		s32 n;

		if (i >= MAX_CPUS)
			break;
		n = scx_bpf_dsq_nr_queued(i);
		if (n > most) {
			most = n;
			victim = i;
		}
	}
	if (victim >= 0 && scx_bpf_dsq_move_to_local(victim)) {
		stat_add(&nr_steals, 1);
		return;
	}
	/* the longest queue had nothing allowed here: try the others */
	bpf_for(i, 0, scx_bpf_nr_cpu_ids()) {
		if (i >= MAX_CPUS)
			break;
		if (i != cpu && scx_bpf_dsq_nr_queued(i) > 0 &&
		    scx_bpf_dsq_move_to_local(i)) {
			stat_add(&nr_steals, 1);
			return;
		}
	}
}

static void export_state(struct task_struct *p, struct task_ctx *tctx)
{
	u32 pid = p->pid;

	if (!TABLE_POLICY)
		return;
	tctx->st.seq++;
	tctx->st.start_time = p->start_time;
	tctx->st.tgid = p->tgid;
	tctx->st.prio = p->prio;
	tctx->st.policy = p->policy;
	bpf_map_update_elem(&task_state, &pid, &tctx->st, BPF_ANY);
}

/* Who wakes whom: runs in the waker's context, before select_cpu. */
SEC("tp_btf/sched_waking")
int BPF_PROG(burst_sched_waking, struct task_struct *p)
{
	struct task_struct *cur = bpf_get_current_task_btf();
	struct task_ctx *tctx = bpf_task_storage_get(&task_ctxs, p, 0, 0);

	if (!tctx)
		return 0;
	tctx->waker_seen = true;
	tctx->waker_same_tgid = cur->tgid == p->tgid;
	tctx->waker_idle = cur->pid == 0;
	return 0;
}

/* The task became runnable. After a sleep this starts a new burst. */
void BPF_STRUCT_OPS(burst_runnable, struct task_struct *p, u64 enq_flags)
{
	struct task_ctx *tctx = lookup_task_ctx(p);

	if (!tctx || !tctx->slept)
		return;
	tctx->slept = false;
	tctx->woken = true;
	tctx->elapsed = 0;
	tctx->n_requeue = 0;

	/* wakeup context of the new burst */
	tctx->st.has_sleep = tctx->last_stop != 0;
	tctx->st.sleep_ns = tctx->st.has_sleep ? scx_bpf_now() - tctx->last_stop : 0;
	tctx->st.is_new = tctx->is_new;
	tctx->st.has_waker = tctx->waker_seen;
	tctx->st.waker_same_tgid = tctx->waker_seen && tctx->waker_same_tgid;
	tctx->st.waker_idle = tctx->waker_seen && tctx->waker_idle;
	tctx->waker_seen = false;
	export_state(p, tctx);
}

void BPF_STRUCT_OPS(burst_running, struct task_struct *p)
{
	struct task_ctx *tctx = lookup_task_ctx(p);
	u32 cpu = scx_bpf_task_cpu(p);
	u64 *dl;

	if (!tctx)
		return;
	tctx->run_start = scx_bpf_now();
	tctx->woken = false;
	if (time_before(vtime_now, tctx->vruntime))
		vtime_now = tctx->vruntime;
	dl = bpf_map_lookup_elem(&cpu_deadline, &cpu);
	if (dl)
		*dl = tctx->deadline;
}

void BPF_STRUCT_OPS(burst_stopping, struct task_struct *p, bool runnable)
{
	struct task_ctx *tctx = lookup_task_ctx(p);
	u32 cpu = scx_bpf_task_cpu(p);
	u64 delta, *dl;

	dl = bpf_map_lookup_elem(&cpu_deadline, &cpu);
	if (dl)
		*dl = 0;
	if (!tctx)
		return;
	tctx->last_stop = scx_bpf_now();
	delta = tctx->last_stop - tctx->run_start;
	tctx->vruntime += to_virtual(delta, p);
	tctx->elapsed += delta;
	if (runnable)
		tctx->n_requeue++;
}

/* y += alpha * (x - y), alpha = 2^-shift, in signed arithmetic */
static u64 ewma(u64 y, u64 x, u32 shift)
{
	return (u64)((s64)y + ((s64)x - (s64)y) / (1LL << shift));
}

/*
 * The task left the runqueue. If it blocked, its burst is complete: fold it
 * into the history (same definitions as features.py: EWMAs start from their
 * first value; ops.stopping has already run, so elapsed is complete).
 */
void BPF_STRUCT_OPS(burst_quiescent, struct task_struct *p, u64 deq_flags)
{
	struct task_ctx *tctx = lookup_task_ctx(p);
	struct task_state *st;
	u64 b, dev;
	u32 pre, state;

	if (!tctx || !(deq_flags & SCX_DEQ_SLEEP))
		return;
	tctx->slept = true;
	st = &tctx->st;
	b = tctx->elapsed;
	pre = tctx->n_requeue > 0 ? EWMA_PREEMPTED_ONE : 0;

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
	state = p->__state;
	st->prev_block_io = (state & TASK_UNINTERRUPTIBLE) && !(state & TASK_NOLOAD);
	st->hist_n++;
	tctx->is_new = false;
	export_state(p, tctx);
}

void BPF_STRUCT_OPS(burst_enable, struct task_struct *p)
{
	struct task_ctx *tctx = lookup_task_ctx(p);

	if (tctx)
		tctx->vruntime = vtime_now;
}

s32 BPF_STRUCT_OPS(burst_init_task, struct task_struct *p, struct scx_init_task_args *args)
{
	struct task_ctx *tctx;

	tctx = bpf_task_storage_get(&task_ctxs, p, 0, BPF_LOCAL_STORAGE_GET_F_CREATE);
	if (!tctx)
		return -ENOMEM;
	/* its first runnable starts a burst */
	tctx->slept = true;
	tctx->is_new = args->fork;
	return 0;
}

void BPF_STRUCT_OPS(burst_exit_task, struct task_struct *p, struct scx_exit_task_args *args)
{
	u32 pid = p->pid;

	bpf_map_delete_elem(&task_state, &pid);
	bpf_map_delete_elem(&pred_tables, &pid);
}

s32 BPF_STRUCT_OPS_SLEEPABLE(burst_init)
{
	s32 err;
	u32 cpu;

	/* one deadline-ordered queue per CPU; queue id = CPU id */
	bpf_for(cpu, 0, scx_bpf_nr_cpu_ids()) {
		err = scx_bpf_create_dsq(cpu, -1);
		if (err)
			return err;
	}
	return 0;
}

void BPF_STRUCT_OPS(burst_exit, struct scx_exit_info *ei)
{
	UEI_RECORD(uei, ei);
}

SCX_OPS_DEFINE(burst_ops,
	       .select_cpu	= (void *)burst_select_cpu,
	       .enqueue		= (void *)burst_enqueue,
	       .dispatch	= (void *)burst_dispatch,
	       .runnable	= (void *)burst_runnable,
	       .running		= (void *)burst_running,
	       .stopping	= (void *)burst_stopping,
	       .quiescent	= (void *)burst_quiescent,
	       .enable		= (void *)burst_enable,
	       .init_task	= (void *)burst_init_task,
	       .exit_task	= (void *)burst_exit_task,
	       .init		= (void *)burst_init,
	       .exit		= (void *)burst_exit,
	       .name		= "burst");
