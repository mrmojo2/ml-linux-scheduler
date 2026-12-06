# 01_system_diagrams: block diagram and flowcharts

| File (in `out/`, as .svg / .pdf / .png) | Shows |
|---|---|
| `00_system_overview` | the whole system: learn → schedule → evaluate |
| `01_procwatch` | how ProcWatch records scheduler events |
| `02_dataset` | features.py: raw events → bursts → one training row per enqueue |
| `03_training` | train.py: training and evaluating BurstNet |
| `04_table_sim` | sim_table.py: choosing the prediction-table design offline |
| `05_scheduler` | the burst scheduler: what happens at each event |
| `06_agent` | agent.py: the BurstNet agent's refresh loop |
| `07_benchmark` | run_scheds.sh + benchmark.py: how configurations were compared |
| `08_concept_burst` | concept: what a CPU burst is, and where predictions are made |
| `09_concept_table` | concept: a per-task prediction table and how the kernel uses it |

Sources are in `src/` (Graphviz `.dot`, and hand-written `.svg` for the burst
timeline). Rebuild everything with `./build.sh` (needs `graphviz` and
`librsvg`'s `rsvg-convert`). Use the PDF versions in LaTeX and the PNG
versions (200 dpi) in Word or slides. Colours: blue = user-space program,
orange = kernel component, yellow = shared BPF map, grey = data/file,
green = workload or start/end, diamond = decision.
