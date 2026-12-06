/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Shared between the BPF scheduler and the userspace agent: the per-task
 * state BPF exposes and the prediction tables the agent writes back.
 *
 * The table layout is "design E" of ml/neural_net/sim_table.py; any change
 * here must be mirrored there (and in the agent).
 *
 * Cell indices (all computed by BPF at the enqueue, from exact values):
 *   L(x)       = floor(log2(1 + x))                 (integer log2)
 *   bucket(x)  = L(x) < 8 ? 0 : min((L(x) - 8) / 2, 12)       13 buckets
 *   nr_bin     = min(L(nr_running), 4)                          5 bins
 *   wakeup:  sleep cell s = no previous sleep ? 0 : 1 + bucket(sleep_ns)
 *            index      = s * 5 + nr_bin                          0 .. 69
 *   requeue: e   = bucket(elapsed_ns)
 *            off = clamp(L(n_requeue) - nreq_base[e], -2, 2) + 2  0 .. 4
 *            index      = 70 + (e * 5 + off) * 5 + nr_bin        70 .. 394
 * Each entry is the predicted remaining burst in ns (0 = no prediction).
 */
#ifndef __BURST_TABLE_H
#define __BURST_TABLE_H

#define TBL_LO			8	/* first bucket starts at 2^8 ns */
#define TBL_WIDTH		2	/* log2 units per bucket */
#define TBL_NB			13	/* sleep / elapsed buckets */
#define TBL_NR_BINS		5
#define TBL_NREQ_R		2	/* requeue-count offsets -2 .. 2 */
#define TBL_NREQ_BINS		(2 * TBL_NREQ_R + 1)
#define TBL_WAKE_ENTRIES	((TBL_NB + 1) * TBL_NR_BINS)			/* 70 */
#define TBL_REQ_ENTRIES		(TBL_NB * TBL_NREQ_BINS * TBL_NR_BINS)		/* 325 */
#define TBL_ENTRIES		(TBL_WAKE_ENTRIES + TBL_REQ_ENTRIES)		/* 395 */

/* Prediction table of one task, written by the agent (key: thread id). */
struct pred_table {
	unsigned long long start_time;	/* task's start time: guards against pid reuse */
	unsigned int pred_ns[TBL_ENTRIES];
	unsigned int _pad;
};

/* Global settings written by the agent once at startup. */
struct table_cfg {
	unsigned int ready;			/* 0 until the agent has written this */
	int nreq_base[TBL_NB];			/* typical L(n_requeue) per elapsed bucket */
	unsigned int fallback_ns[TBL_ENTRIES];	/* for tasks without their own table */
};

/*
 * What the agent needs to know about a task (key: thread id). BPF updates it
 * when a burst ends (history) and when a task wakes up (wakeup context).
 * Feature definitions follow ml/neural_net/features.py. Missing history is
 * 0 with the has_* flag clear.
 */
struct task_state {
	unsigned long long start_time;	/* task's start time (pid reuse guard) */
	unsigned long long seq;		/* increments on every update */
	int tgid;
	int prio;			/* p->prio: 100..139 for fair tasks */
	unsigned int policy;		/* SCHED_NORMAL / BATCH / IDLE ... */

	/* wakeup context of the current (or last) burst */
	unsigned int has_sleep;		/* there was a previous burst */
	unsigned long long sleep_ns;	/* time blocked before this wakeup */
	unsigned int is_new;		/* first burst of a new task */
	unsigned int has_waker;		/* the sched_waking was seen */
	unsigned int waker_same_tgid;
	unsigned int waker_idle;	/* woken from idle, i.e. an interrupt */

	/* history of completed bursts */
	unsigned int hist_n;		/* completed bursts so far */
	unsigned int prev_block_io;	/* last burst ended in I/O sleep */
	unsigned long long prev_ns[3];	/* last three burst lengths */
	unsigned long long ewma_fast;	/* alpha 1/2 */
	unsigned long long ewma_slow;	/* alpha 1/8 */
	unsigned long long ewma_absdev;	/* alpha 1/8 of |burst - previous ewma_slow| */
	unsigned long long ewma_sleep;	/* alpha 1/8 of sleep_ns */
	unsigned int ewma_preempted;	/* alpha 1/8 of "was preempted", x 65536 */
	unsigned int has_absdev;
	unsigned int has_ewma_sleep;
	unsigned int _pad;
};

#define EWMA_PREEMPTED_ONE	65536

#endif /* __BURST_TABLE_H */
