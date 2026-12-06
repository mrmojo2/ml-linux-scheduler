CC        := clang
BPF_CLANG := clang
BPFTOOL   := bpftool

ARCH := $(shell uname -m | sed -e 's/x86_64/x86/' -e 's/aarch64/arm64/')

CFLAGS     := -g -O2 -Wall -I./ -I../include
BPF_CFLAGS := -g -O2 -Wall -Wno-missing-declarations -D'BPF_NO_KFUNC_PROTOTYPES=' -target bpf -D__TARGET_ARCH_$(ARCH) -I./ -I../include

BIN     := bin
APP     := $(BIN)/burst
BPF_OBJ := $(BIN)/burst.bpf.o
SKEL    := $(BIN)/burst.skel.h

.PHONY: all clean

all: $(APP)

$(BIN):
	mkdir -p $(BIN)

$(APP): burst.c $(SKEL) | $(BIN)
	$(CC) $(CFLAGS) -I$(BIN) $< -lbpf -lelf -lz -o $@

$(SKEL): $(BPF_OBJ)
	$(BPFTOOL) gen skeleton $< > $@

$(BPF_OBJ): burst.bpf.c vmlinux.h | $(BIN)
	$(BPF_CLANG) $(BPF_CFLAGS) -c $< -o $@

# generated from the running kernel only if missing
vmlinux.h:
	$(BPFTOOL) btf dump file /sys/kernel/btf/vmlinux format c > $@

clean:
	rm -rf $(BIN)
