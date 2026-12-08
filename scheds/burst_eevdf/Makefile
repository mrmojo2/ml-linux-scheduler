CC        := clang
BPF_CLANG := clang
BPFTOOL   := bpftool

ARCH := $(shell uname -m | sed -e 's/x86_64/x86/' -e 's/aarch64/arm64/')

# vmlinux.h and burst_table.h are shared with the burst scheduler
CFLAGS     := -g -O2 -Wall -I../burst
BPF_CFLAGS := -g -O2 -Wall -Wno-missing-declarations -target bpf -D__TARGET_ARCH_$(ARCH) -I../burst

BIN     := bin
APP     := $(BIN)/burst_trace
BPF_OBJ := $(BIN)/burst_trace.bpf.o
SKEL    := $(BIN)/burst_trace.skel.h

.PHONY: all clean

all: $(APP)

$(BIN):
	mkdir -p $(BIN)

$(APP): burst_trace.c $(SKEL) | $(BIN)
	$(CC) $(CFLAGS) -I$(BIN) $< -lbpf -lelf -lz -o $@

$(SKEL): $(BPF_OBJ)
	$(BPFTOOL) gen skeleton $< > $@

$(BPF_OBJ): burst_trace.bpf.c ../burst/burst_table.h ../burst/vmlinux.h | $(BIN)
	$(BPF_CLANG) $(BPF_CFLAGS) -c $< -o $@

clean:
	rm -rf $(BIN)
