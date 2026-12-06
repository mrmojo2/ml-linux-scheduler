% FIG1_TARGET_DISTRIBUTION  What the model has to predict.
%
% Histogram of the target (remaining burst at each enqueue) over the whole
% dataset, separately for wakeups and requeues. Shows why the target is on a
% log scale (it spans 1 µs to 100 ms) and the spike of CPU-bound tasks at the
% 100 ms cap.
S = pw_style();
[H, ~] = pw_read('target_hist.csv');      % bin_left, wakeup, requeue (counts)
x = H(:, 1) + 0.125;                       % bin centres (bins are 0.25 wide)
wake = H(:, 2) / 1e3;
req = H(:, 3) / 1e3;

h = pw_figure(S);
ax = axes(h);
hold(ax, 'on');
p1 = stairs(ax, H(:, 1), wake, 'Color', S.blue, 'LineWidth', S.lw);
p2 = stairs(ax, H(:, 1), req, 'Color', S.orange, 'LineWidth', S.lw);
pw_axes(ax, S);
set(ax, 'XTick', S.time_ticks, 'XTickLabel', S.time_labels);
xlim(ax, [H(1, 1), S.cap + 0.5]);
xlabel(ax, 'remaining burst at the enqueue (log scale)', 'Color', S.ink2);
ylabel(ax, 'enqueues (thousands per bin)', 'Color', S.ink2);
legend(ax, [p1 p2], {'wakeup', 'requeue (after preemption)'}, ...
       'Location', 'north', 'Box', 'off', 'TextColor', S.ink);

% direct label on the cap spike
[ymax, i] = max(req(end-1:end));
text(ax, S.cap - 0.3, ymax, sprintf('capped at 100 ms\n(CPU-bound tasks)'), ...
     'HorizontalAlignment', 'right', 'VerticalAlignment', 'top', ...
     'Color', S.ink, 'FontSize', S.font - 1);
title(ax, sprintf('Target distribution: %s enqueues', ...
      regexprep(sprintf('%d', round(sum(H(:, 2) + H(:, 3)))), '(\d)(?=(\d{3})+$)', '$1,')), ...
      'Color', S.ink, 'FontWeight', 'normal');
pw_save(h, 'fig1_target_distribution');
