% FIG5_ERROR_BY_MODEL  Headline comparison of all predictors on the test set.
%
% Mean absolute log2 error (1 = off by a factor 2; lower is better) of every
% predictor. Left: all test enqueues. Right: enqueues with >= 1 ms remaining.
% These are exactly the numbers train.py reported (read from meta.json).
S = pw_style();
fid = fopen(fullfile('data', 'metrics.csv'));
C = textscan(fid, '%s %f %f %f %f %f', 'Delimiter', ',', 'HeaderLines', 1);
fclose(fid);
names = C{1};
vals = {C{2}, 'all enqueues'; C{4}, 'remaining burst ≥ 1 ms'};
n = numel(names);

h = pw_figure(S, 7.5);
for s = 1:2
  ax = axes(h, 'Position', {[0.20 0.11 0.33 0.82], [0.62 0.11 0.33 0.82]}{s});
  hold(ax, 'on');
  v = vals{s, 1};
  for i = 1:n
    c = S.grey;
    if strcmp(names{i}, 'BurstNet')
      c = S.blue;
    end
    rectangle(ax, 'Position', [0, n + 1 - i - 0.3, v(i), 0.6], ...
              'FaceColor', c, 'EdgeColor', 'none');
    text(ax, v(i), n + 1 - i, sprintf('  %.2f', v(i)), 'Color', S.ink, ...
         'FontSize', S.font - 1, 'VerticalAlignment', 'middle');
  end
  pw_axes(ax, S);
  set(ax, 'YGrid', 'off', 'YTick', 1:n, 'YTickLabel', flipud(names(:)), ...
          'YColor', S.ink);
  if s == 2
    set(ax, 'YTickLabel', {});
  end
  xlim(ax, [0 ceil(max(v)) * 1.15]); ylim(ax, [0.4 n + 0.6]);
  xlabel(ax, 'mean |log_2 error|  (lower is better)', 'Color', S.ink2);
  title(ax, vals{s, 2}, 'Color', S.ink, 'FontWeight', 'normal');
end
pw_save(h, 'fig5_error_by_model');
