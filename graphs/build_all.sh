#!/usr/bin/env bash
# Rebuild the report material: diagrams, figures and documents.
#   graphs/build_all.sh          diagrams, figures 9-17, PDFs
#   graphs/build_all.sh --all    also re-export and redraw figures 1-8
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$(cd .. && pwd)

echo "== 01 system diagrams"
01_system_diagrams/build.sh

if [[ ${1:-} == --all ]]; then
	echo "== 02 prediction results (figures 1-8)"
	"$ROOT/ml/.venv/bin/python" 02_prediction_results/export_data.py
	(cd "$ROOT/ml/neural_net" && ../.venv/bin/python sim_table.py data/enqueues.csv --model models/run1)
	(cd 02_prediction_results && octave --no-gui make_all.m)
fi

echo "== 03 scheduler results (figures 9-17)"
python3 03_scheduler_results/export_results.py
(cd 03_scheduler_results && octave --no-gui make_all.m)

echo "== 04 documents"
04_documents/build.sh
