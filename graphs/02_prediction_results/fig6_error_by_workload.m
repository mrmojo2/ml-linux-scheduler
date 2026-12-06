% FIG6_ERROR_BY_WORKLOAD  Where each predictor wins or loses.
%
% Mean absolute log2 error per workload (lower is better) for the classic EWMA
% predictor, the MLFQ-style heuristic and BurstNet, on each workload's test
% enqueues. Shows that the learned model's advantage comes from mixed and
% latency-sensitive workloads, while for pure CPU hogs the simple "has run long,
% will keep running" rule is as good.
S = pw_style();
[P, names] = pw_read('per_label.csv');
labels = strsplit(strtrim(fileread(fullfile('data', 'labels.txt'))), "\n");
show = {'ewma_eighth', 'EWMA 1/8',   S.orange;
        'mlfq',        'MLFQ-style', S.aqua;
        'burstnet',    'BurstNet',   S.blue};
V = zeros(rows(P), rows(show));
for k = 1:rows(show)
  V(:, k) = P(:, strcmp(names, show{k, 1}));
end

h = pw_figure(S, 8.5);
ax = axes(h);
hold(ax, 'on');
nl = rows(V); nm = columns(V);
w = 0.8 / nm;                              % bar width; small gap between bars
ph = zeros(1, nm);
for k = 1:nm
  x = (1:nl) - 0.4 + (k - 0.5) * w;
  ph(k) = bar(ax, x, V(:, k), w * 0.85, 'FaceColor', show{k, 3}, 'EdgeColor', 'none');
end
pw_axes(ax, S);
ymax = ceil(max(V(:)));
set(ax, 'XGrid', 'off', 'XTick', 1:nl, 'XTickLabel', {});
xlim(ax, [0.4 nl + 0.6]);
ylim(ax, [0 ymax]);
% rotated workload names drawn as text (tick-label rotation is not printed)
for i = 1:nl
  text(ax, i + 0.15, -0.03 * ymax, labels{i}, 'Rotation', 25, ...
       'HorizontalAlignment', 'right', 'VerticalAlignment', 'top', ...
       'Color', S.ink, 'FontSize', S.font);
end
p = get(ax, 'Position');
set(ax, 'Position', [p(1) p(2) + 0.08 p(3) p(4) - 0.08]);
ylabel(ax, 'mean |log_2 error|  (lower is better)', 'Color', S.ink2);
legend(ax, ph, show(:, 2), 'Location', 'northeast', 'Box', 'off', ...
       'TextColor', S.ink);
title(ax, 'Prediction error per workload (test set)', 'Color', S.ink, ...
      'FontWeight', 'normal');
pw_save(h, 'fig6_error_by_workload');
