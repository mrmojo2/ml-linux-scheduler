/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Loader for burst_trace.bpf.c: attaches the tracepoints and pins the
 * task_state map at /sys/fs/bpf/burst_eevdf/task_state for the agent
 * (agent.py --eevdf). The kernel's own scheduler keeps scheduling.
 *
 *   sudo ./bin/burst_trace [-i SECONDS] [-q]
 */
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <linux/types.h>
#include <bpf/libbpf.h>
#include "burst_trace.skel.h"

#define PIN_DIR  "/sys/fs/bpf/burst_eevdf"
#define PIN_PATH PIN_DIR "/task_state"

static volatile int exit_req;

static void on_signal(int sig)
{
	exit_req = 1;
}

int main(int argc, char **argv)
{
	struct burst_trace_bpf *skel;
	int interval = 5, quiet = 0, opt, err;

	while ((opt = getopt(argc, argv, "i:qh")) != -1) {
		switch (opt) {
		case 'i':
			interval = atoi(optarg) > 0 ? atoi(optarg) : 5;
			break;
		case 'q':
			quiet = 1;
			break;
		default:
			fprintf(stderr, "usage: %s [-i SECONDS] [-q]\n", argv[0]);
			return opt != 'h';
		}
	}

	libbpf_set_strict_mode(LIBBPF_STRICT_ALL);
	skel = burst_trace_bpf__open_and_load();
	if (!skel) {
		fprintf(stderr, "cannot load burst_trace: %s\n", strerror(errno));
		return 1;
	}
	err = burst_trace_bpf__attach(skel);
	if (err) {
		fprintf(stderr, "cannot attach burst_trace: %s\n", strerror(-err));
		burst_trace_bpf__destroy(skel);
		return 1;
	}
	mkdir(PIN_DIR, 0700);
	unlink(PIN_PATH);	/* left over from a crashed run */
	if (bpf_map__pin(skel->maps.task_state, PIN_PATH)) {
		fprintf(stderr, "cannot pin %s (is bpffs mounted on /sys/fs/bpf?)\n", PIN_PATH);
		burst_trace_bpf__destroy(skel);
		return 1;
	}
	signal(SIGINT, on_signal);
	signal(SIGTERM, on_signal);
	printf("burst_trace attached: task_state pinned at %s; the kernel's scheduler "
	       "is unchanged (Ctrl-C to detach)\n", PIN_PATH);
	fflush(stdout);

	unsigned long long pb = 0, pw = 0, pr = 0;
	while (!exit_req) {
		sleep(interval);
		if (quiet || exit_req)
			continue;
		unsigned long long b = skel->bss->nr_bursts, w = skel->bss->nr_wakeups;
		unsigned long long r = skel->bss->nr_requeues;
		printf("bursts/s %8.0f  wakeups/s %8.0f  preemptions/s %8.0f\n",
		       (double)(b - pb) / interval, (double)(w - pw) / interval,
		       (double)(r - pr) / interval);
		fflush(stdout);
		pb = b; pw = w; pr = r;
	}
	bpf_map__unpin(skel->maps.task_state, PIN_PATH);
	rmdir(PIN_DIR);
	burst_trace_bpf__destroy(skel);
	printf("burst_trace detached\n");
	return 0;
}
