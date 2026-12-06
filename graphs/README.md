# graphs/: everything for the report

Figures, diagrams and explanatory documents. Each numbered folder is one
self-contained section; the number is the order in which a reader (or the
report) needs them.

| Folder | Contents | Explained in |
|---|---|---|
| `01_system_diagrams/` | block diagram of the whole system and one flowchart per component | `04_documents/system_guide.pdf` |
| `02_prediction_results/` | figures 1–8: the dataset, training and prediction accuracy of BurstNet, and the table simulation (before the scheduler was built) | `04_documents/prediction_figures_guide.pdf` |
| `03_scheduler_results/` | figures 9–17: benchmark results of every scheduler configuration (after it was built) | `04_documents/scheduler_results_guide.pdf` |
| `04_documents/` | the three PDFs: system guide, guide to figures 1–8, guide to figures 9–17 | |
| `shared/` | Octave style helpers (`pw_*.m`: colours, fonts, saving) used by every figure | |

Inside every figure section the layout is the same:

```
NN_section/
  README.md        what the figures are and how to regenerate them
  export_*.py      collects the numbers from the project into data/
  data/            plot-ready CSV files (the exact numbers plotted)
  figNN_*.m        one Octave script per figure
  make_all.m       runs every figNN_*.m
  figures/         the output: figNN_*.pdf (vector, for LaTeX/Word) and .png (300 dpi, for slides)
```

## Rebuild everything

```sh
graphs/build_all.sh            # diagrams, figures 9-17, the three PDFs
graphs/build_all.sh --all      # also re-exports and redraws figures 1-8 (slow: runs the model)
```

Needs: graphviz, librsvg (`rsvg-convert`), octave (run with `--no-gui`),
pandoc and chromium. Figures 1–8 also need `ml/.venv` and the dataset in
`ml/neural_net/data/`.

## Adding something new

* **New results** (for example a new experiment): create `05_<name>/` with the
  layout above. Add `addpath(fullfile('..', 'shared'))` at the top of its
  `make_all.m` to get the shared style, number its figures after the last
  existing one (18, 19, ...), and add it to this table and to `build_all.sh`.
* **New diagram**: add `src/NN_name.dot` (or `.svg`) in `01_system_diagrams/`
  and run its `build.sh`.
* **New document**: add `NAME.md` (and optionally `NAME.title.html`) in
  `04_documents/`; its `build.sh` turns every `.md` into a PDF.
