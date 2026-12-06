#!/usr/bin/env bash
# Build the project documents: NAME.md -> NAME.html -> NAME.pdf
#
# Needs: pandoc, chromium. Images come from ../01_system_diagrams/out (run its
# build.sh first) and ../0N_*/figures (run each section's make_all.m).
# Usage: ./build.sh [NAME ...]      (default: every *.md here except README.md)
set -euo pipefail
cd "$(dirname "$0")"
docs=("$@")
if [[ ${#docs[@]} -eq 0 ]]; then
	for f in *.md; do [[ $f == README.md ]] || docs+=("${f%.md}"); done
fi
for n in "${docs[@]}"; do
	depth=2
	[[ $n == *figures_guide || $n == *results_guide ]] && depth=1   # subsections repeat per figure
	extra=()
	[[ -f $n.title.html ]] && extra=(--include-before-body "$n.title.html")
	pandoc "$n.md" "${extra[@]}" -f markdown+fenced_divs+pipe_tables+implicit_figures -t html5 -s \
		--toc --toc-depth=$depth --css style.css --metadata toc-title="Contents" \
		--resource-path=. -o "$n.html"
	chromium --headless --disable-gpu --no-pdf-header-footer --allow-file-access-from-files \
		--print-to-pdf="$PWD/$n.pdf" "file://$PWD/$n.html" 2>/dev/null
	echo "built $n.pdf"
done
