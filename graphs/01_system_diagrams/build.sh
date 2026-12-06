#!/usr/bin/env bash
# Render every diagram in src/ (Graphviz .dot and hand-written .svg) to
# out/NAME.svg, out/NAME.pdf and out/NAME.png (200 dpi).
#
# Needs: graphviz (dot), rsvg-convert (librsvg).
# Usage: ./build.sh            (from anywhere)
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p out
for f in src/*.dot; do
	n=$(basename "$f" .dot)
	dot -Tsvg "$f" -o "out/$n.svg"
	dot -Tpdf "$f" -o "out/$n.pdf"
	rsvg-convert -d 200 -p 200 -z 2 -b white "out/$n.svg" -o "out/$n.png"
	echo "built $n"
done
for f in src/*.svg; do
	[[ -e $f ]] || continue
	n=$(basename "$f" .svg)
	cp "$f" "out/$n.svg"
	rsvg-convert -f pdf "$f" -o "out/$n.pdf"
	rsvg-convert -z 2 -b white "$f" -o "out/$n.png"
	echo "built $n"
done
