% FIG7_EXAMPLE_TIMELINE  Predictions for one real thread, enqueue by enqueue.
%
% Consecutive enqueues of a single thread from the test set (a schbench worker
% running in the 'mixed' workload). Dots: the actual remaining burst; filled =
% wakeup, hollow = requeue after preemption. Lines: what EWMA 1/8 and BurstNet
% predicted at each enqueue, before knowing the answer.
S = pw_style();
[T, names] = pw_read('timeline.csv');
col = @(n) T(:, strcmp(names, n));
idx = col('idx');
actual = col('actual');
req = col('is_requeue') == 1;
task = strtrim(fileread(fullfile('data', 'timeline_task.txt')));

h = pw_figure(S, 8.5);
ax = axes(h);
hold(ax, 'on');
p1 = plot(ax, idx, col('ewma_eighth'), '-', 'Color', S.orange, 'LineWidth', S.lw);
p2 = plot(ax, idx, col('burstnet'), '-', 'Color', S.blue, 'LineWidth', S.lw);
p3 = plot(ax, idx(~req), actual(~req), 'o', 'MarkerSize', 4, ...
          'MarkerFaceColor', S.ink, 'MarkerEdgeColor', S.ink);
p4 = plot(ax, idx(req), actual(req), 'o', 'MarkerSize', 4, ...
          'MarkerFaceColor', 'w', 'MarkerEdgeColor', S.ink);
pw_axes(ax, S);
set(ax, 'YTick', S.time_ticks, 'YTickLabel', S.time_labels);
ylim(ax, [9.5 S.cap + 0.5]); xlim(ax, [0 max(idx) + 1]);
xlabel(ax, 'consecutive enqueues of the thread', 'Color', S.ink2);
ylabel(ax, 'remaining burst (log scale)', 'Color', S.ink2);
% fixed layout: plot on top, one-row legend underneath
set(ax, 'Position', [0.14 0.30 0.83 0.60]);
lg = legend(ax, [p3 p4 p1 p2], {'actual (wakeup)', 'actual (requeue)', ...
       'EWMA 1/8 prediction', 'BurstNet prediction'}, ...
       'Orientation', 'horizontal', 'Box', 'off', ...
       'TextColor', S.ink, 'FontSize', S.font - 1);
set(lg, 'Position', [0.08 0.02 0.88 0.07]);
title(ax, ['Example: ' task], 'Color', S.ink, 'FontWeight', 'normal');
pw_save(h, 'fig7_example_timeline');
