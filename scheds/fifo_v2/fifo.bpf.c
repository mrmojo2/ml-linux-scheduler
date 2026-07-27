#include <vmlinux.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>
#include <scx/common.bpf.h>

char LICENSE[] SEC("license") = "GPL";

#define SHARED_DSQ 0	//this our FIFO dispatch queue(DSQ)

UEI_DEFINE(uei);	//UEI (User Exit Info) is a scx mechanism for passing an exit message from the bpf side to the loader when the scheduler is unload or errors out


//defining a fifo_dispatch function that puts tasks in the cpu (using FIFO policy) whenever its idle
//NOTE: scheduling functions need to be defined using the BPF_STRUCT_OPS macro instead of normal function defination like fifo_dispatch(....)  
//the BPF_STRUCT_OPS macro makes sure that our funciton will statisfy what the kernel is expecting and the ebpf verifier

void BPF_STRUCT_OPS(fifo_dispatch,s32 cpu, struct task_struct *prev){
	scx_bpf_dsq_move_to_local(SHARED_DSQ);
}


//defining a fifo_enque fn that is called by kernel whenever a task is runnable (it puts it in the global fifo queue)
void BPF_STRUCT_OPS(fifo_enqueue,struct task_struct *p,u64 flags){
	//SCX_SLICE_DFL is the default time slice each process gets so in a way its more like a round robin than a fifo..true fifo would starve other processes
	scx_bpf_dsq_insert(p,SHARED_DSQ,SCX_SLICE_DFL,flags);		}


//defining what to do when scheduler is being loaded (for FIFO just create a DSQ)
s32 BPF_STRUCT_OPS_SLEEPABLE(fifo_init){
	return scx_bpf_create_dsq(SHARED_DSQ,-1);
}

//define what to do when scheduler is being unloaded 
void BPF_STRUCT_OPS(fifo_exit,struct scx_exit_info *ei){
	UEI_RECORD(uei,ei);
}

//NOTE: this struct is implicitly a map (BPF_MAP_TYPE_STRUCT_OPS)...think of maps as memory of the bpf program
SCX_OPS_DEFINE(fifo_ops,
    .enqueue  = (void *)fifo_enqueue,
    .dispatch = (void *)fifo_dispatch,
    .init     = (void *)fifo_init,
    .exit     = (void *)fifo_exit,
    .name     = "my_fifo_sched"
);
