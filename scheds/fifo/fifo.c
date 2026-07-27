#include <stdio.h>
#include <signal.h>
#include <unistd.h>
#include <bpf/bpf.h>

#include <scx/common.h>
#include "fifo.skel.h"


static volatile int exit_req;
static void sigint_handler(int sig){
	exit_req = 1;
}

int main(void){
	struct fifo_bpf *skel;
	struct bpf_link *link;
	
	skel = fifo_bpf__open_and_load();
	if(!skel){
		fprintf(stderr,"failed to open/load skeleton\n");
		return 1;
	}

	signal(SIGINT,sigint_handler);		//handle CTL+C
	signal(SIGTERM,sigint_handler);		//handle other terminations like power off,kill etc

	//make our fifo the active scheduler
	//bpf_map__attach_struct_ops() registers and activates our custom scheduling policy (defined in the fifo_ops map in fifo.bpf.c) by dynamically binding the functins to the live linux kernel
	link = bpf_map__attach_struct_ops(skel->maps.fifo_ops);
	if(!link){
		fprintf(stderr,"failed to attach struct_ops..check permissions and if sched_ext enabled\n");
		fifo_bpf__destroy(skel);
		return 1;
	}

	printf("FIFO scheduler attached --press CTRL+C to unload and return to default\n");
	while(!exit_req && !UEI_EXITED(skel,uei)){		//NOTE: uei defined in fifo.bpf.c as a global variable
		sleep(1);
	}

	bpf_link__destroy(link);
	fifo_bpf__destroy(skel);
	return 0;
	
}
