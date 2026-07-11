#ifndef CONTEXT_H
#define CONTEXT_H

#define TASK_COMM_LEN 16

struct switch_event{
	__u32 prev_prio;
	__u64 duration_ns;
	char prev_comm[TASK_COMM_LEN];	
};

#endif
