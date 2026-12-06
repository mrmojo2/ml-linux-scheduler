% FIG14_CAPPING  What capping the predicted slice at 3 ms changes, for the
% "ran long" rule and for BurstNet. Hollow dot = uncapped (slices up to
% 12 ms), filled dot = capped (never longer than 3 ms). The dashed line is
% our scheduler with fixed 3 ms slices.
S = pw_style();
D = sr_data();
pairs = [3 4; 5 6];               % uncapped, capped
P = {D.schbench, 9, 1e-3, 'schbench: slowest 1% of requests', 'request p99, ms (lower is better)';
     D.schbench, 5, 1e-3, 'schbench: slowest 1% of wakeups', 'wakeup p99, ms (lower is better)';
     D.schbench, 11, 1, 'schbench: requests completed', 'requests per second (higher is better)';
     D.mixed, 5, 1, 'mixed: slowest 1% of wakeups', 'wakeup p99, µs (lower is better)'};
pos = {[0.22 0.64 0.32 0.22], [0.66 0.64 0.32 0.22]; [0.22 0.20 0.32 0.22], [0.66 0.20 0.32 0.22]};
h = pw_figure(S, 9.5);
for k = 1:4
  [r, c] = deal(ceil(k / 2), mod(k - 1, 2) + 1);
  ax = sr_axes(h, S, pos{r, c});
  M = P{k, 1}; col = P{k, 2}; sc = P{k, 3};
  f = mean(sr_runs(M, 2, col)) * sc;
  plot(ax, [f f], [0.4 2.6], '--', 'Color', S.fam(2, :) * 0.75, 'LineWidth', 0.8);
  allv = f;
  for i = 1:2
    y = 3 - i;
    a = mean(sr_runs(M, pairs(i, 1), col)) * sc;
    b = mean(sr_runs(M, pairs(i, 2), col)) * sc;
    cc = S.fam(D.family(pairs(i, 1)), :);
    plot(ax, [a b], [y y], '-', 'Color', cc, 'LineWidth', 2);
    plot(ax, a, y, 'o', 'MarkerSize', 6, 'MarkerFaceColor', 'w', 'MarkerEdgeColor', cc, 'LineWidth', 1.5);
    plot(ax, b, y, 'o', 'MarkerSize', 6, 'MarkerFaceColor', cc, 'MarkerEdgeColor', cc);
    allv = [allv a b];
  end
  ylim(ax, [0.4 2.6]);
  xlim(ax, [0 max(allv) * 1.15]);
  set(ax, 'YGrid', 'off', 'YTick', 1:2, 'YColor', S.ink);
  if c == 1
    set(ax, 'YTickLabel', {'BurstNet', '''ran long'' rule'});
  else
    set(ax, 'YTickLabel', {});
  end
  sr_title(ax, S, P{k, 4}, P{k, 5});
end
% key
ax = axes(h, 'Position', [0 0 1 0.07], 'Visible', 'off'); hold(ax, 'on');
xlim(ax, [0 1]); ylim(ax, [0 1]);
plot(ax, 0.22, 0.5, 'o', 'MarkerSize', 6, 'MarkerFaceColor', 'w', 'MarkerEdgeColor', S.ink2, 'LineWidth', 1.5);
text(ax, 0.235, 0.5, 'uncapped (up to 12 ms)', 'Color', S.ink, 'FontSize', S.font - 1.5);
plot(ax, 0.46, 0.5, 'o', 'MarkerSize', 6, 'MarkerFaceColor', S.ink2, 'MarkerEdgeColor', S.ink2);
text(ax, 0.475, 0.5, 'capped at 3 ms', 'Color', S.ink, 'FontSize', S.font - 1.5);
plot(ax, [0.65 0.68], [0.5 0.5], '--', 'Color', S.fam(2, :) * 0.75, 'LineWidth', 0.8);
text(ax, 0.69, 0.5, 'fixed 3 ms slices', 'Color', S.ink, 'FontSize', S.font - 1.5);
pw_save(h, 'fig14_capping');
