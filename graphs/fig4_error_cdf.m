% FIG4_ERROR_CDF  How often each predictor is within a given factor.
%
% Cumulative distribution of the prediction error: for each factor on the
% x-axis, the share of test enqueues whose prediction was within that factor
% of the actual remaining burst. Higher and further left is better. Left: all
% enqueues. Right: enqueues with >= 1 ms remaining (where the slice matters).
S = pw_style();
[D, names] = pw_read('test_sample.csv');
col = @(n) D(:, strcmp(names, n));
actual = col('actual');
models = {'ewma_eighth', 'EWMA 1/8',   S.orange;
          'mlfq',        'MLFQ-style', S.aqua;
          'linear',      'linear',     S.yellow;
          'burstnet',    'BurstNet',   S.blue};
subsets = {true(size(actual)), 'all enqueues';
           actual >= S.long,  'remaining burst ≥ 1 ms'};
xs = linspace(0, 5, 501);                  % |log2 error|: 0 .. 32x

h = pw_figure(S, 8);
for s = 1:2
  ax = axes(h, 'Position', {[0.10 0.10 0.36 0.84], [0.55 0.10 0.33 0.84]}{s});
  hold(ax, 'on');
  m = subsets{s, 1};
  ph = zeros(1, rows(models));
  ends = zeros(1, rows(models));
  for k = 1:rows(models)
    e = sort(abs(col(models{k, 1})(m) - actual(m)));
    F = arrayfun(@(t) sum(e <= t), xs) / numel(e) * 100;
    ph(k) = plot(ax, xs, F, '-', 'Color', models{k, 3}, 'LineWidth', S.lw);
    ends(k) = F(end);
  end
  if s == 2
    % direct labels at the right end, nudged apart so they never overlap
    [ys, order] = sort(ends);
    for j = 2:numel(ys)
      ys(j) = max(ys(j), ys(j - 1) + 6);
    end
    ys = ys - max(0, ys(end) - 101);
    for j = 1:numel(order)
      text(ax, xs(end) + 0.08, ys(j), models{order(j), 2}, 'Color', S.ink, ...
           'FontSize', S.font - 2, 'VerticalAlignment', 'middle');
    end
  end
  pw_axes(ax, S);
  set(ax, 'XTick', 0:5, 'XTickLabel', {'1×', '2×', '4×', '8×', '16×', '32×'});
  xlim(ax, [0 5]); ylim(ax, [0 100]);
  xlabel(ax, 'prediction within a factor of', 'Color', S.ink2);
  if s == 1
    ylabel(ax, 'share of test enqueues (%)', 'Color', S.ink2);
    legend(ax, ph, models(:, 2), 'Location', 'southeast', 'Box', 'off', ...
           'TextColor', S.ink, 'FontSize', S.font - 1);
  end
  nstr = regexprep(sprintf('%d', sum(m)), '(\d)(?=(\d{3})+$)', '$1,');
  title(ax, sprintf('%s (n = %s)', subsets{s, 2}, nstr), 'Color', S.ink, ...
        'FontWeight', 'normal');
end
pw_save(h, 'fig4_error_cdf');
