CC          := clang
BPF_CLANG   := clang
BPFTOOL     := bpftool

CFLAGS      := -g -O2 -I./ -I../include
BPF_CFLAGS  := -g -O2 -target bpf -D__TARGET_ARCH_X86 -I./ -I../include

BIN := bin

APP      := $(BIN)/fifo
BPF_OBJ  := $(BIN)/fifo.bpf.o
SKEL     := ./fifo.skel.h

.PHONY: all clean

all: $(APP)

$(BIN):
	mkdir -p $(BIN)

$(APP): fifo.c $(SKEL) | $(BIN)
	$(CC) $(CFLAGS) $< -lbpf -lelf -lz -o $@

$(SKEL): $(BPF_OBJ)
	$(BPFTOOL) gen skeleton $< > $@

$(BPF_OBJ): fifo.bpf.c vmlinux.h | $(BIN)
	$(BPF_CLANG) $(BPF_CFLAGS) -c $< -o $@

vmlinux.h:
	$(BPFTOOL) btf dump file /sys/kernel/btf/vmlinux format c > $@

clean:
	rm -rf $(BIN) vmlinux.h
