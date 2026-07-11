# ProcWatch

An eBPF-based Linux process scheduler tracer.

`ProcWatch` attaches to the Linux scheduler's `sched_switch` tracepoint and records every context switch that occurs on the system. For each switch, it measures how long the outgoing process was scheduled on the CPU and writes the collected information to a CSV file for later analysis.

The project is implemented using **libbpf**, **CO-RE (Compile Once – Run Everywhere)**, **BPF Ring Buffers**, and the **libbpf skeleton API**.

---

# Features

- Trace every scheduler context switch
- Measure actual CPU time slice used by each process
- Transfer events from kernel to userspace using a BPF Ring Buffer
- Asynchronous CSV logging using a dedicated writer thread
- Uses libbpf skeletons to minimize boilerplate
- CO-RE compatible through `vmlinux.h`

---

# Background

## What is eBPF?

eBPF (Extended Berkeley Packet Filter) is a virtual machine inside the Linux kernel that allows small sandboxed programs to execute safely in kernel context.

Unlike kernel modules, eBPF programs:

- cannot crash the kernel through arbitrary memory access
- are verified before loading
- execute within strict resource limits
- communicate with userspace through BPF maps

Because they execute inside the kernel, eBPF programs can observe events with very low overhead.

Examples include:

- Process scheduling
- System calls
- Network packets
- File operations
- Security monitoring
- Performance profiling

---

## Tracepoints

This project attaches to the scheduler tracepoint

```
sched:sched_switch
```

Every time Linux performs a context switch, the kernel invokes the eBPF program.

The tracepoint provides information such as

- previous process
- next process
- priorities
- PIDs
- scheduling state

---

# Project Structure

```
procwatch/
│
├── procwatch.bpf.c      # eBPF program
├── procwatch.c          # Userspace loader
├── context_switch.h     # Shared event structure
├── procwatch.skel.h     # Generated libbpf skeleton
├── vmlinux.h            # CO-RE kernel type information
├── Makefile
└── README.md
```

---

# CO-RE and vmlinux.h

Modern libbpf applications use **Compile Once – Run Everywhere (CO-RE)**.

Instead of hardcoding kernel structure layouts, the compiler generates relocation information using BTF (BPF Type Format).

The file

```
vmlinux.h
```

contains C definitions of kernel structures generated from your running kernel.

Generate it with

```bash
bpftool btf dump file /sys/kernel/btf/vmlinux format c > vmlinux.h
```

You only need to regenerate this file when compiling against a different kernel.

---

# Skeleton Files

Instead of manually opening objects, loading programs, locating maps and attaching tracepoints, libbpf can generate a skeleton.

Generate it with

```bash
bpftool gen skeleton procwatch.bpf.o > procwatch.skel.h
```

The generated skeleton exposes convenient helper functions such as

```c
procwatch_bpf__open();
procwatch_bpf__load();
procwatch_bpf__attach();
procwatch_bpf__destroy();
```

as well as typed access to maps

```c
skel->maps.events
```

and programs

```c
skel->progs.handle_switch
```

This significantly reduces boilerplate compared to the raw libbpf API.

---

# High-Level Architecture

```
                   Context Switch
                          │
                          ▼
                eBPF Tracepoint Program
                          │
                          ▼
                  BPF Ring Buffer
                          │
═══════════════════════════════════════════
                          │
                  Reader Thread
                          │
               Lock-protected Queue
                          │
                  Writer Thread
                          │
                          ▼
                     trace.csv
```

---

# How the eBPF Program Works

Whenever a scheduler context switch occurs

1. The scheduler invokes the tracepoint.
2. The eBPF program executes.
3. Information about the switch is collected.
4. The time slice used by the outgoing process is computed.
5. An event structure is filled.
6. The event is submitted to the ring buffer.

The eBPF program performs **no file I/O** and allocates no dynamic memory.

Its only responsibility is collecting data and forwarding it to userspace as quickly as possible.

---

# Ring Buffer

The BPF Ring Buffer is a high-performance mechanism for sending events from kernel space to userspace.

For every context switch

```
reserve space
        ↓
fill event
        ↓
submit
```

The userspace application blocks waiting for events.

When the kernel submits a new event, libbpf wakes the userspace reader automatically.

---

# Userspace Program

The userspace program performs the following steps

1. Load the generated skeleton.
2. Verify and load the eBPF program.
3. Attach it to the scheduler tracepoint.
4. Create a ring buffer reader.
5. Spawn a CSV writer thread.
6. Poll the ring buffer until the program exits.

---

# Reader Thread

The ring buffer callback performs only lightweight work.

```
Receive Event
      ↓
Copy into queue
      ↓
Return immediately
```

Keeping the callback short minimizes the possibility of the kernel ring buffer overflowing.

---

# Writer Thread

The writer thread waits for queued events.

When events become available it

- removes a batch of events
- formats them
- appends them to `trace.csv`

Separating file I/O from ring buffer processing prevents slow disk operations from delaying event consumption.

---

# Output

Example CSV

```text
comm,prio,duration_ns
bash,120,1523084
firefox,120,831942
systemd,120,224101
...
```

The generated CSV can later be imported into

- Excel
- LibreOffice Calc
- Python (Pandas)
- R
- MATLAB

for further scheduling analysis.

---

# Building

Compile the project

```bash
make
```

Run

```bash
sudo ./bin/procwatch
```

Stop

```
Ctrl+C
```

The collected trace is written to

```
trace.csv
```

---

# Requirements

- Linux kernel with eBPF support
- BTF enabled (`/sys/kernel/btf/vmlinux`)
- clang
- bpftool
- libbpf
- pthread

---

# Notes

This project is intended as a learning exercise demonstrating modern libbpf development using

- CO-RE
- Skeletons
- Tracepoints
- Ring Buffers
- Multi-threaded userspace event processing
