% FIG11_THROUGHPUT  The CPU-heavy benchmarks: work done per second, relative
% to Linux's EEVDF (100 %). Dots are the 3 runs, the bar the mean of the runs.
% Everything lies within a few percent: no configuration costs throughput.
S = pw_style();
D = sr_data();
ids = [1 2 3 4 5 6 7];
B = {D.cpu, 'cpu: 16 workers on 8 CPUs'; D.matrix, 'matrix: 8 matrix workers'};
h = pw_figure(S, 7.5);
for k = 1:2
  ax = sr_axes(h, S, {[0.25 0.2 0.30 0.66], [0.665 0.2 0.30 0.66]}{k});
  M = B{k, 1};
  base = mean(sr_runs(M, 1, 5));
  n = numel(ids);
  plot(ax, [100 100], [0.4 n + 0.6], '--', 'Color', S.fam(1, :), 'LineWidth', 0.8);
  for i = 1:n
    y = n + 1 - i;
    r = 100 * sr_runs(M, ids(i), 5) / base;
    c = S.fam(D.family(ids(i)), :);
    plot(ax, [min(r) max(r)], [y y], '-', 'Color', c, 'LineWidth', 2.5);
    plot(ax, mean(r) * [1 1], y + [-0.3 0.3], '-', 'Color', S.ink, 'LineWidth', 1.2);
    plot(ax, r, y * ones(size(r)), 'o', 'MarkerSize', 4, 'MarkerFaceColor', c, ...
         'MarkerEdgeColor', 'w', 'LineWidth', 0.5);
    text(ax, 106.5, y, sprintf('%.1f %%', mean(r)), 'Color', S.ink, ...
         'FontSize', S.font - 1.5, 'VerticalAlignment', 'middle', 'HorizontalAlignment', 'right');
  end
  ylim(ax, [0.4 n + 0.6]); xlim(ax, [94 106.5]);
  set(ax, 'XTick', 94:2:104);
  sr_ylabels(ax, S, D, ids, k == 1);
  sr_title(ax, S, B{k, 2}, 'work per second, % of Linux EEVDF');
end
pw_save(h, 'fig11_throughput');
