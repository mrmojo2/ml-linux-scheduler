% FIG3_PREDICTED_VS_ACTUAL  Predicted vs actual remaining burst (test set).
%
% Each panel is a 2-D histogram: every test enqueue is placed by its actual
% remaining burst (x) and the predicted one (y); colour = how many enqueues
% fall in that cell (log scale; white = none). A perfect predictor puts
% everything on the diagonal y = x; the two thin lines mark a factor-2 error.
% Left: the classic EWMA 1/8 burst predictor. Right: BurstNet. Same axes and
% colour scale in both panels.
S = pw_style();
[D, names] = pw_read('test_sample.csv');
col = @(n) D(:, strcmp(names, n));
actual = col('actual');
models = {'ewma_eighth', 'EWMA 1/8 (classic)'; 'burstnet', 'BurstNet'};

lo = 10; hi = S.cap + 0.3;                 % axis range in log2(ns)
nb = 70;
edges = linspace(lo, hi, nb + 1);
ctr = (edges(1:end-1) + edges(2:end)) / 2;
bin = @(v) min(max(floor((v - lo) / (hi - lo) * nb) + 1, 1), nb);

% common colour scale across panels
counts = cell(1, 2);
for k = 1:2
  counts{k} = accumarray([bin(col(models{k, 1})) bin(actual)], 1, [nb nb]);
end
cmax = log10(max(cellfun(@(c) max(c(:)), counts)));
% Empty cells must print white. Transparency is not kept when printing, so
% map them below the colour range onto a white first colour-map entry.
cmap = [1 1 1; S.seq(30:end, :)];
below = cmax / (rows(cmap) - 1);

% keep every tick on the grid, but label only every other one (no overlap)
labs = S.time_labels;
labs(1:2:end) = {''};

h = pw_figure(S, 8.5);
pos = {[0.14 0.11 0.32 0.76], [0.52 0.11 0.32 0.76]};   % equal-size panels
for k = 1:2
  ax = axes(h, 'Position', pos{k});
  C = log10(counts{k});
  C(isinf(C)) = -1;
  imagesc(ax, ctr, ctr, C);
  set(ax, 'YDir', 'normal');
  colormap(ax, cmap);
  caxis(ax, [-below cmax]);
  hold(ax, 'on');
  plot(ax, [lo hi], [lo hi], '-', 'Color', S.ink, 'LineWidth', 1);
  plot(ax, [lo hi], [lo hi] + 1, '-', 'Color', S.ink2, 'LineWidth', 0.5);
  plot(ax, [lo hi], [lo hi] - 1, '-', 'Color', S.ink2, 'LineWidth', 0.5);
  pw_axes(ax, S);
  set(ax, 'XTick', S.time_ticks, 'XTickLabel', labs, ...
          'YTick', S.time_ticks, 'YTickLabel', labs, 'Layer', 'top');
  axis(ax, [lo hi lo hi]);
  xlabel(ax, 'actual remaining burst', 'Color', S.ink2);
  if k == 1
    ylabel(ax, 'predicted remaining burst', 'Color', S.ink2);
  else
    set(ax, 'YTickLabel', {});
  end
  err = abs(col(models{k, 1}) - actual);
  title(ax, sprintf('%s\nmean error %.2f, within 2×: %.0f%%', models{k, 2}, ...
        mean(err), 100 * mean(err <= 1)), 'Color', S.ink, 'FontWeight', 'normal');
end
p = get(ax, 'Position');
cb = colorbar(ax, 'Position', [p(1) + p(3) + 0.03, p(2), 0.02, p(4)]);
set(cb, 'YLim', [0 cmax], 'YTick', 0:floor(cmax), 'YTickLabel', ...
    arrayfun(@(e) sprintf('%d', 10^e), 0:floor(cmax), 'UniformOutput', false), ...
    'YColor', S.ink2, 'FontSize', S.font - 1);
ylabel(cb, 'enqueues per cell', 'Color', S.ink2);
pw_save(h, 'fig3_predicted_vs_actual');
