% FIG13_LATENCY_PERCENTILES  Latency at the typical case (p50) and in the tail
% (p90, p99, p99.9), mean of 3 runs, log scale. Linux's EEVDF, our scheduler
% with fixed slices, the capped "ran long" rule and BurstNet.
S = pw_style();
D = sr_data();
ids = [1 2 4 5];
style = {'-', '--', '-', '-'};
P = {D.schbench, 3:6, 'schbench: wakeup latency'; D.schbench, 7:10, 'schbench: request latency';
     D.mixed, 3:6, 'mixed: wakeup latency'; D.mixed, 7:10, 'mixed: request latency'};
pos = {[0.11 0.63 0.37 0.29], [0.60 0.63 0.37 0.29]; [0.11 0.19 0.37 0.29], [0.60 0.19 0.37 0.29]};
ticks = [1 10 100 1e3 1e4 1e5 1e6];
labels = {'1 µs', '10 µs', '100 µs', '1 ms', '10 ms', '100 ms', '1 s'};
h = pw_figure(S, 13);
for k = 1:4
  [r, c] = deal(ceil(k / 2), mod(k - 1, 2) + 1);
  ax = sr_axes(h, S, pos{r, c});
  set(ax, 'YScale', 'log');
  hl = zeros(1, numel(ids));
  for i = 1:numel(ids)
    M = P{k, 1};
    v = mean(M(M(:, 1) == ids(i), P{k, 2}), 1);
    col = S.fam(D.family(ids(i)), :);
    hl(i) = plot(ax, 1:4, v, style{i}, 'Color', col, 'LineWidth', S.lw, 'Marker', 'o', ...
                 'MarkerSize', 4, 'MarkerFaceColor', col, 'MarkerEdgeColor', 'w');
  end
  v = P{k, 1}(ismember(P{k, 1}(:, 1), ids), P{k, 2});
  lo = 10 ^ floor(log10(min(v(:)))); hi = 10 ^ ceil(log10(max(v(:))));
  ylim(ax, [lo hi]); xlim(ax, [0.7 4.3]);
  keep = ticks >= lo & ticks <= hi;
  set(ax, 'XTick', 1:4, 'XTickLabel', {'p50', 'p90', 'p99', 'p99.9'}, ...
          'YTick', ticks(keep), 'YTickLabel', labels(keep), 'YMinorGrid', 'off', 'YMinorTick', 'off');
  sr_title(ax, S, P{k, 3});
end
lg = legend(hl, D.label(ids), 'Orientation', 'horizontal', 'Box', 'off', 'TextColor', S.ink, ...
            'FontSize', S.font - 1.5);
set(lg, 'Position', [0.12 0.02 0.8 0.05]);
pw_save(h, 'fig13_latency_percentiles');
