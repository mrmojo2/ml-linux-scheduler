% FIG17_AGENT_TIMELINE  The BurstNet agent during the whole benchmark session
% (configuration "BurstNet"), one point per 5 s stats line of agent.log.
% Shaded bands mark the four benchmarks (3 runs each). Top: time one refresh
% took (average and worst in each 5 s), against the 16 ms refresh period.
% Middle: the agent's CPU use, also for the dry run. Bottom: tables written
% per second. Timing is aligned from the log's end time (about +/- 5 s).
S = pw_style();
A = dlmread(fullfile('data', 'agent_burst_table.csv'), ',', 1, 0);
Y = dlmread(fullfile('data', 'agent_burst_table_dry.csv'), ',', 1, 0);
Ph = dlmread(fullfile('data', 'phases_burst_table.csv'), ',', 1, 0);
bn = {'cpu', 'matrix', 'schbench', 'mixed'};
h = pw_figure(S, 13);
tmax = max(A(:, 1));
pos = {[0.11 0.69 0.86 0.23], [0.11 0.39 0.86 0.23], [0.11 0.09 0.86 0.23]};
for p = 1:3
  ax = sr_axes(h, S, pos{p});
  if p == 1
    set(ax, 'YScale', 'log'); yl = [0.04 5000];
  elseif p == 2
    yl = [0 48];
  else
    yl = [0 1500];
  end
  for b = 1:4
    r = Ph(Ph(:, 1) == b, :);
    x0 = max(min(r(:, 3)), 0); x1 = max(r(:, 4));
    if mod(b, 2) == 1
      patch(ax, [x0 x1 x1 x0], yl([1 1 2 2]), S.grid * 0.98, 'EdgeColor', 'none');
    end
    if p == 1
      text(ax, (x0 + x1) / 2, 2500, bn{b}, 'Color', S.ink2, 'FontSize', S.font - 1.5, ...
           'HorizontalAlignment', 'center');
    end
  end
  if p == 1
    h3 = plot(ax, [0 tmax], [16 16], '--', 'Color', S.ink, 'LineWidth', 0.8);
    h1 = plot(ax, A(:, 1), A(:, 6), '-', 'Color', S.fam(5, :), 'LineWidth', S.lw);
    h2 = plot(ax, A(:, 1), A(:, 5), '-', 'Color', S.fam(4, :), 'LineWidth', S.lw);
    set(ax, 'YTick', [1 10 100 1000], 'YTickLabel', {'1', '10', '100', '1000'}, 'YMinorGrid', 'off');
    lg = legend(ax, [h2 h1 h3], {'average refresh', 'slowest refresh in 5 s', 'refresh period (16 ms)'}, ...
           'Box', 'off', 'FontSize', S.font - 2, 'TextColor', S.ink, 'Orientation', 'horizontal');
    set(lg, 'Location', 'south');
    sr_title(ax, S, 'time to refresh all tables (ms, log scale)');
  elseif p == 2
    h1 = plot(ax, Y(:, 1), Y(:, 8), '-', 'Color', S.fam(5, :), 'LineWidth', S.lw);
    h2 = plot(ax, A(:, 1), A(:, 8), '-', 'Color', S.fam(4, :), 'LineWidth', S.lw);
    legend(ax, [h2 h1], {'BurstNet', 'agent only (dry run)'}, 'Box', 'off', ...
           'Location', 'north', 'FontSize', S.font - 2, 'TextColor', S.ink, 'Orientation', 'horizontal');
    sr_title(ax, S, 'agent CPU use (% of one CPU; the machine has 8)');
  else
    plot(ax, A(:, 1), A(:, 4), '-', 'Color', S.fam(4, :), 'LineWidth', S.lw);
    sr_title(ax, S, 'prediction tables written per second', 'seconds since the agent started');
  end
  xlim(ax, [0 tmax]); ylim(ax, yl);
  if p < 3
    set(ax, 'XTickLabel', {});
  end
  set(ax, 'Layer', 'top');
end
pw_save(h, 'fig17_agent_timeline');
