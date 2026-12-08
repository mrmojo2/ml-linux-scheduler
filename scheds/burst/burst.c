/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Loader for the burst scheduler. See burst.bpf.c and README.md.
 *
 *   sudo ./bin/burst [-p fixed|mlfq|table] [-s SLICE_US] [-m MIN_US] [-M MAX_US]
 *                    [-l LAG_US] [-P] [-i SECONDS] [-q]
 */
#include <errno.h>
#include <getopt.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <string.h>
#include <unistd.h>
#include <bpf/bpf.h>
#include <scx/common.h>
#include "burst.skel.h"

#define PIN_DIR "/sys/fs/bpf/burst"

static const char help[] =
"Usage: %s [options]\n"
"\n"
"  -p POLICY   slice policy: fixed (default), mlfq, table (BurstNet\n"
"              predictions written by the userspace agent; maps pinned in\n"
"              " PIN_DIR "), or table_dl (the same predictions set only the\n"
"              deadline; every slice stays -s)\n"
"  -s US       fixed slice, and mlfq slice before any history (default 3000)\n"
"  -m US       mlfq/table minimum slice (default 250)\n"
"  -M US       mlfq/table maximum slice (default 12000)\n"
"  -l US       maximum wakeup credit, in nice-0 microseconds (default 6000)\n"
"  -P          disable wakeup preemption\n"
"  -i SECONDS  statistics interval (default 1)\n"
"  -q          do not print statistics\n"
"  -h          this help\n";

static volatile int exit_req;

static void on_signal(int sig)
{
	exit_req = 1;
}

static unsigned long long parse_us(const char *s, const char *what)
{
	char *end;
	unsigned long long v = strtoull(s, &end, 10);

	if (*s == '\0' || *end != '\0' || v == 0) {
		fprintf(stderr, "invalid %s: %s\n", what, s);
		exit(1);
	}
	return v * 1000ULL;
}

/* table mode: pin the maps the agent uses, so it can open them by path */
static struct bpf_map *pinned_map(struct burst_bpf *skel, int i)
{
	struct bpf_map *maps[] = { skel->maps.task_state, skel->maps.pred_tables,
				   skel->maps.table_cfg };
	return maps[i];
}

static const char *pin_names[] = { "task_state", "pred_tables", "table_cfg" };

static void unpin_maps(struct burst_bpf *skel)
{
	char path[256];

	for (int i = 0; i < 3; i++) {
		snprintf(path, sizeof(path), PIN_DIR "/%s", pin_names[i]);
		bpf_map__unpin(pinned_map(skel, i), path);
	}
	rmdir(PIN_DIR);
}

static int pin_maps(struct burst_bpf *skel)
{
	char path[256];

	mkdir(PIN_DIR, 0700);
	for (int i = 0; i < 3; i++) {
		snprintf(path, sizeof(path), PIN_DIR "/%s", pin_names[i]);
		unlink(path);	/* left over from a crashed run */
		if (bpf_map__pin(pinned_map(skel, i), path)) {
			fprintf(stderr, "cannot pin %s (is bpffs mounted on /sys/fs/bpf?)\n", path);
			unpin_maps(skel);
			return -1;
		}
	}
	return 0;
}

int main(int argc, char **argv)
{
	struct burst_bpf *skel;
	struct bpf_link *link;
	int interval = 1, quiet = 0, opt;
	const char *policy = "fixed";

	libbpf_set_strict_mode(LIBBPF_STRICT_ALL);
	skel = SCX_OPS_OPEN(burst_ops, burst_bpf);

	while ((opt = getopt(argc, argv, "p:s:m:M:l:Pi:qh")) != -1) {
		switch (opt) {
		case 'p':
			if (!strcmp(optarg, "fixed"))
				skel->rodata->policy = 0;
			else if (!strcmp(optarg, "mlfq"))
				skel->rodata->policy = 1;
			else if (!strcmp(optarg, "table"))
				skel->rodata->policy = 2;
			else if (!strcmp(optarg, "table_dl"))
				skel->rodata->policy = 3;
			else {
				fprintf(stderr, "unknown policy: %s\n", optarg);
				return 1;
			}
			policy = optarg;
			break;
		case 's':
			skel->rodata->slice_ns = parse_us(optarg, "slice");
			break;
		case 'm':
			skel->rodata->slice_min_ns = parse_us(optarg, "minimum slice");
			break;
		case 'M':
			skel->rodata->slice_max_ns = parse_us(optarg, "maximum slice");
			break;
		case 'l':
			skel->rodata->lag_max_ns = parse_us(optarg, "lag");
			break;
		case 'P':
			skel->rodata->wakeup_preempt = false;
			break;
		case 'i':
			interval = atoi(optarg);
			if (interval < 1)
				interval = 1;
			break;
		case 'q':
			quiet = 1;
			break;
		default:
			fprintf(stderr, help, argv[0]);
			return opt == 'h' ? 0 : 1;
		}
	}
	if (skel->rodata->slice_min_ns > skel->rodata->slice_max_ns) {
		fprintf(stderr, "minimum slice is larger than the maximum\n");
		return 1;
	}

	SCX_OPS_LOAD(skel, burst_ops, burst_bpf, uei);
	link = SCX_OPS_ATTACH(skel, burst_ops, burst_bpf);
	if (skel->rodata->policy >= 2 && pin_maps(skel)) {
		bpf_link__destroy(link);
		burst_bpf__destroy(skel);
		return 1;
	}

	signal(SIGINT, on_signal);
	signal(SIGTERM, on_signal);

	printf("burst scheduler attached: policy=%s slice=%lluus min=%lluus max=%lluus "
	       "lag=%lluus preempt=%s (Ctrl-C to detach)\n", policy,
	       (unsigned long long)skel->rodata->slice_ns / 1000,
	       (unsigned long long)skel->rodata->slice_min_ns / 1000,
	       (unsigned long long)skel->rodata->slice_max_ns / 1000,
	       (unsigned long long)skel->rodata->lag_max_ns / 1000,
	       skel->rodata->wakeup_preempt ? "on" : "off");
	fflush(stdout);

	unsigned long long pw = 0, pr = 0, pd = 0, pk = 0, psw = 0, psr = 0, ps = 0, pi = 0,
			   ptt = 0, ptf = 0, ptn = 0;
	while (!exit_req && !UEI_EXITED(skel, uei)) {
		sleep(interval);
		if (quiet)
			continue;
		unsigned long long w = skel->bss->nr_wakeups, r = skel->bss->nr_requeues;
		unsigned long long d = skel->bss->nr_direct, k = skel->bss->nr_preempt_kicks;
		unsigned long long sw = skel->bss->sum_slice_wakeup;
		unsigned long long sr = skel->bss->sum_slice_requeue;
		unsigned long long st = skel->bss->nr_steals;
		unsigned long long ik = skel->bss->nr_idle_kicks;
		unsigned long long dw = w - pw, dr = r - pr;

		printf("wakeups/s %8.0f (idle cpu %4.1f%%)  requeues/s %7.0f  "
		       "preempt kicks/s %7.0f  steals/s %6.0f  idle kicks/s %6.0f  "
		       "avg request: wakeup %6.0fus requeue %6.0fus\n",
		       (double)dw / interval, dw ? 100.0 * (d - pd) / dw : 0.0,
		       (double)dr / interval, (double)(k - pk) / interval,
		       (double)(st - ps) / interval, (double)(ik - pi) / interval,
		       dw ? (double)(sw - psw) / dw / 1000 : 0.0,
		       dr ? (double)(sr - psr) / dr / 1000 : 0.0);
		fflush(stdout);
		if (skel->rodata->policy >= 2) {
			unsigned long long tt = skel->bss->nr_tbl_task;
			unsigned long long tf = skel->bss->nr_tbl_fallback;
			unsigned long long tn = skel->bss->nr_tbl_none;
			unsigned long long all = (tt - ptt) + (tf - ptf) + (tn - ptn);

			printf("    slice source: own table %5.1f%%  fallback table %5.1f%%  "
			       "none (default slice) %5.1f%%\n",
			       all ? 100.0 * (tt - ptt) / all : 0.0,
			       all ? 100.0 * (tf - ptf) / all : 0.0,
			       all ? 100.0 * (tn - ptn) / all : 0.0);
			fflush(stdout);
			ptt = tt; ptf = tf; ptn = tn;
		}
		pw = w; pr = r; pd = d; pk = k; psw = sw; psr = sr; ps = st; pi = ik;
	}

	bpf_link__destroy(link);
	if (skel->rodata->policy >= 2)
		unpin_maps(skel);
	int code = UEI_REPORT(skel, uei);
	burst_bpf__destroy(skel);
	return code;
}
