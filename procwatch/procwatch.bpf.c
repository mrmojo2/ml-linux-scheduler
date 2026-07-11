#include "vmlinux.h"
#include "context_switch.h"

#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>

char LICENSE[] SEC("license") = "GPL";


//ring buffer to send context switch events(of completed bursts) data to userspace loader program
struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 1<<20);		//1MB
} events SEC(".maps");

//scratchpad to store the timestamp of when it a particular pid was scheduled in
//pid->timestamp_of_when_scheduled
struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(max_entries, 4096);
	__type(key, __u32);
	__type(value,__u64);
} start_times SEC(".maps");


SEC("tracepoint/sched/sched_switch")
int handle_switch(struct trace_event_raw_sched_switch *ctx){
	__u64 ts = bpf_ktime_get_ns();				//reads from hardware clock that measures nanoseconds since boot
	
	//handling outgoing task i.e previous task
	__u32 prev_pid = ctx->prev_pid;
	__u64 *start_ts = bpf_map_lookup_elem(&start_times,&prev_pid);
	

	if(start_ts){	//if we have the start time for the outgoing task compute the duration and store to ringbuffer
		__u64 delta = ts - *start_ts;

		struct switch_event *e;
		e = bpf_ringbuf_reserve(&events,sizeof(*e),0);
		if(e){
			e->duration_ns = delta;
			e->prev_prio = ctx->prev_prio;
			__builtin_memcpy(e->prev_comm,ctx->prev_comm,TASK_COMM_LEN);	
		
			bpf_ringbuf_submit(e, 0);
		}

		bpf_map_delete_elem(&start_times, &prev_pid);
	}

	//store the starting time of the next task i.e next task
	__u32 next_pid = ctx->next_pid;
	bpf_map_update_elem(&start_times, &next_pid, &ts, BPF_ANY);

	return 0;
}
