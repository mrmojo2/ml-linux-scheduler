#include <bpf/libbpf.h>
#include <bpf/bpf.h>
#include <stdio.h>
#include <unistd.h>
#include <signal.h>
#include <pthread.h>

#include "context_switch.h"
#include "procwatch.skel.h"

///////////////////////////////////////////////////////////////////////////////
//	Dynamic Queue Implementation
///////////////////////////////////////////////////////////////////////////////
#define QUEUE_SIZE (1<<14)	//16384 slots
#define QUEUE_MASK (QUEUE_SIZE - 1)

static struct switch_event queue[QUEUE_SIZE];
static size_t q_head = 0;
static size_t q_tail = 0;


static volatile sig_atomic_t running = 1;
static uint64_t dropped_events = 0;
static FILE *csv;
static pthread_mutex_t csv_mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t csv_cond = PTHREAD_COND_INITIALIZER;



static void sigint_handler(int s){
	running = 0;
}

static int handle_rb_event(void *ctx,void *data, size_t data_size){
	struct switch_event *e = (struct switch_event*) data;
	
	pthread_mutex_lock(&csv_mutex);

	size_t next_head = (q_head + 1) & QUEUE_MASK;
	if(next_head != q_tail){	//TODO: HANDLE WHAT HAPPENS IF QUEUE FULLL
		queue[q_head] = *e;
		q_head = next_head;
		pthread_cond_signal(&csv_cond);
	}else{
		dropped_events++;
	}

	
	pthread_mutex_unlock(&csv_mutex);
	return 0;
}

//////////////////////////////////////////////////////////////////////////////////////
//		Writer thread
///////////////////////////////////////////////////////////////////////////////////////
#define BATCH_SIZE 256

static void *csv_writer(void *arg){
	struct switch_event batch[BATCH_SIZE];
	while(1){
		int count = 0;
		pthread_mutex_lock(&csv_mutex);

		//sleep when queue is empty
		while(q_head == q_tail && running){
			pthread_cond_wait(&csv_cond, &csv_mutex);
		}
		
		//drain upto BATCHSIZE events
		while(q_tail != q_head && count < BATCH_SIZE){
			batch[count++] = queue[q_tail];
			q_tail = (q_tail+1) & QUEUE_MASK;
		}

		int should_exit = (!running && q_head == q_tail);
		pthread_mutex_unlock(&csv_mutex);

		//write the batch to the disk outside the lock
		for(int i=0; i<count; i++){
			fprintf(csv, "%s,%u,%llu\n",batch[i].prev_comm,batch[i].prev_prio,batch[i].duration_ns);
		}
		if(count > 0)	fflush(csv);
		if(should_exit) break;
	}
	return NULL;
}



int main(){	
	signal(SIGINT,sigint_handler);
	
	csv = fopen("trace.csv","w");
	if(!csv){
		perror("fopen");
		return 1;
	}
	fprintf(csv,"comm,prio,duration_ns\n");

	struct procwatch_bpf *skel = procwatch_bpf__open_and_load();
	if(!skel){
		fprintf(stderr,"ERROR: Failed to load BPF\n");
		return 1;
	}

	if(procwatch_bpf__attach(skel)){
		fprintf(stderr,"ERROR: Failed to attach\n");
		return 1;
	}

	struct ring_buffer *rb = ring_buffer__new(bpf_map__fd(skel->maps.events),handle_rb_event,NULL,NULL);
	if(!rb){
		fprintf(stderr,"ERROR: Failed to create ring buffer\n");
		return 1;
	}

	pthread_t writer_tid;
	pthread_create(&writer_tid, NULL,csv_writer,NULL);
	fprintf(stdout,"Capturing to trace.csv.....Ctrl+C to stop\n");

	while(running){
		ring_buffer__poll(rb,100);
	}
	//drain whatever left in the ring buffer after exit
	ring_buffer__poll(rb,100);

	//wake writer in case it is sleeping on an empty queue at shutdown
	pthread_mutex_lock(&csv_mutex);
	pthread_cond_signal(&csv_cond);
	pthread_mutex_unlock(&csv_mutex);

	pthread_join(writer_tid,NULL);
	
	ring_buffer__free(rb);
	procwatch_bpf__destroy(skel);
	fclose(csv);
	
	fprintf(stdout,"\nNo of context switches dropped: %lu\n",dropped_events);

	return 0;


}
