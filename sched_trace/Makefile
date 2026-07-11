all: ./bin/procwatch

./bin/procwatch: procwatch.c procwatch.skel.h
	clang procwatch.c -o ./bin/procwatch -lbpf

procwatch.skel.h: ./bin/procwatch.bpf.o
	bpftool gen skeleton ./bin/procwatch.bpf.o > procwatch.skel.h

./bin/procwatch.bpf.o: procwatch.bpf.c
	clang -O2 -g -target bpf -c procwatch.bpf.c -o ./bin/procwatch.bpf.o

clean:
	rm -f ./bin/procwatch
	rm -f ./bin/procwatch.bpf.o
	rm -f procwatch.skel.h
