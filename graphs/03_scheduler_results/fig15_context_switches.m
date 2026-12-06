% FIG15_CONTEXT_SWITCHES  Evidence that the slice rules really changed the
% slices: context switches during each 30 s run of the CPU-heavy benchmarks
% (from perf stat). Longer slices mean fewer switches. Bars = mean of 3 runs,
% dots = runs, dashed = Linux's EEVDF.
S = pw_style();
D = sr_data();
ids = [1 2 3 4 5 6 7];
B = {D.cpu, 'cpu: context switches per run'; D.matrix, 'matrix: context switches per run'};
h = pw_figure(S, 7.5);
for k = 1:2
  ax = sr_axes(h, S, {[0.25 0.2 0.30 0.66], [0.665 0.2 0.30 0.66]}{k});
  sr_hbars(ax, S, D, ids, B{k, 1}, 3, 1e-3, '%.0f k', 1);
  sr_ylabels(ax, S, D, ids, k == 1);
  x = max(B{k, 1}(ismember(B{k, 1}(:, 1), ids), 3)) * 1e-3;
  xlim(ax, [0 x * 1.3]);
  sr_title(ax, S, B{k, 2}, 'thousands per 30 s run');
end
pw_save(h, 'fig15_context_switches');
