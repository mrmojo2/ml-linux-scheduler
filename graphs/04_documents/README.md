# 04_documents: explanatory PDFs

| File | What it is |
|---|---|
| `system_guide.pdf` | the whole system for non-specialists: how it works, design choices and why, tests, results and their meaning; the reference for writing the report |
| `prediction_figures_guide.pdf` | how to read figures 1–8 (`../02_prediction_results/figures/`), with suggested captions |
| `scheduler_results_guide.pdf` | how to read figures 9–17 (`../03_scheduler_results/figures/`), with suggested captions |

Each PDF is built from `NAME.md` and its title page `NAME.title.html`, with
`style.css`. Rebuild with `./build.sh` (all) or `./build.sh NAME`; build the
diagrams and figures first (`../build_all.sh` does everything in order).
Needs pandoc and chromium. The `.html` files are intermediate output.
