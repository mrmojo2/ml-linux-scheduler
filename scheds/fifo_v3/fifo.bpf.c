#include <vmlinux.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>
#include <scx/common.bpf.h>

char LICENSE[] SEC("license") = "GPL";

#define FALLBACK_DSQ 256	//fallback queue for when cannot put a task to its previous ()set high so it doesnt conflict with cpu dsq)

UEI_DEFINE(uei);	//UEI (User Exit Info) is a scx mechanism for passing an exit message from the bpf side to the loader when the scheduler is unload or errors out


//defining a fifo_dispatch function that puts tasks in the cpu (using FIFO policy) whenever its idle
//NOTE: scheduling functions need to be defined using the BPF_STRUCT_OPS macro instead of normal function defination like fifo_dispatch(....)  
//the BPF_STRUCT_OPS macro makes sure that our funciton will statisfy what the kernel is expecting and the ebpf verifier

void BPF_STRUCT_OPS(fifo_dispatch,s32 cpu, struct task_struct *prev){
	if(!scx_bpf_dsq_move_to_local(cpu)) //check its own dsqs first 
        scx_bpf_dsq_move_to_local(FALLBACK_DSQ);
}

//select_cpu reuns specifiically on the wakeup path...when a sleeping task becomes runnable, this fires before enqueue and its job is to find an idle cpu to send the task to bypass enqueue
s32 BPF_STRUCT_OPS(fifo_select_cpu,struct task_struct *p,s32 prev_cpu,u64 wake_flags){
    bool is_idle = false;
    s32 cpu;
    
    cpu = scx_bpf_select_cpu_dfl(p,prev_cpu,wake_flags, &is_idle);

    if(is_idle){
        //found an idle cpu...dispatch straight here bypassing the queue
        scx_bpf_dsq_insert(p,SCX_DSQ_LOCAL,SCX_SLICE_DFL,0);
    }
    return cpu;
}


//defining a fifo_enque fn that is called by kernel whenever a task is runnable (it puts it in the global fifo queue)
void BPF_STRUCT_OPS(fifo_enqueue,struct task_struct *p,u64 flags){
	//SCX_SLICE_DFL is the default time slice each process gets so in a way its more like a round robin than a fifo..true fifo would starve other processes
	s32 cpu = scx_bpf_task_cpu(p);                              //get the cpu it last ran on to minimize cache misses
    if(bpf_cpumask_test_cpu(cpu,p->cpus_ptr))
        scx_bpf_dsq_insert(p,cpu,SCX_SLICE_DFL,flags);
    else
        scx_bpf_dsq_insert(p,FALLBACK_DSQ,SCX_SLICE_DFL,flags);
}


//defining what to do when scheduler is being loaded (for FIFO just create a DSQ for each cpu)
s32 BPF_STRUCT_OPS_SLEEPABLE(fifo_init){
    scx_bpf_create_dsq(FALLBACK_DSQ,-1);
    s32 cpu,err;
    bpf_for(cpu,0,scx_bpf_nr_cpu_ids()){
        err = scx_bpf_create_dsq(cpu,-1);   //dsq_id == cpu_id
        if(err){
            return err;
        }
    }
	return 0;
}

//define what to do when scheduler is being unloaded 
void BPF_STRUCT_OPS(fifo_exit,struct scx_exit_info *ei){
	UEI_RECORD(uei,ei);
}

//NOTE: this struct is implicitly a map (BPF_MAP_TYPE_STRUCT_OPS)...think of maps as memory of the bpf program
SCX_OPS_DEFINE(fifo_ops,
    .select_cpu = (void *)fifo_select_cpu,
    .enqueue  = (void *)fifo_enqueue,
    .dispatch = (void *)fifo_dispatch,
    .init     = (void *)fifo_init,
    .exit     = (void *)fifo_exit,
    .name     = "my_fifov3_sched"
);
