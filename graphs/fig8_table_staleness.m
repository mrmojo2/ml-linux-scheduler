% FIG8_TABLE_STALENESS  Option B: how much accuracy the prediction tables keep.
%
% Offline simulation (ml/neural_net/sim_table.py) of the userspace-agent design:
% every T ms the agent runs BurstNet and writes a prediction table per task;
% at each enqueue BPF looks up one entry, picked by quantities it knows exactly
% at that moment. x-axis: refresh period T ("fresh" = a snapshot taken just
% before every enqueue, i.e. only the table approximation, no staleness).
% y-axis: mean |log2 error| on the test set (lower is better).
% Lines: table designs, from the simplest (A: indexed by sleep / elapsed time
% only) to the richest (D: also by requeue count and runqueue length); E is D
% with half as many entries. Reference lines: BurstNet with exact per-enqueue
% features, and the MLFQ-style heuristic. Left: all enqueues. Right: enqueues
% with >= 1 ms remaining.
S = pw_style();
fid = fopen(fullfile('data', 'optionb_sim.csv'));
C = textscan(fid, '%s %f %s %f %f %f %f %f %f %f', 'Delimiter', ',', ...
             'Whitespace', '', 'HeaderLines', 1, 'EmptyValue', NaN);
fclose(fid);
design = C{1}; variant = C{3}; period = C{4};
mae = {C{5}, C{7}};
panel = {'all enqueues', 'remaining burst ≥ 1 ms'};

% designs drawn, as an ordered refinement: light -> dark blue
show = {'A: sleep | elapsed', 'A', 0.30;
        'B: A + requeue count', 'B', 0.50;
        'C: B + runqueue (wakeup)', 'C', 0.70;
        'D: B + runqueue (both)', 'D', 0.95};
xfresh = -1.6;                                  % where "fresh" is drawn
xt = [xfresh, log2([1 4 16 64 256 1000])];
xl = {'fresh', '1', '4', '16', '64', '256', '1000'};
ref = @(name) find(strcmp(design, name), 1);

h = pw_figure(S, 8.5);
pos = {[0.09 0.13 0.34 0.82], [0.55 0.13 0.34 0.82]};
for s = 1:2
  ax = axes(h, 'Position', pos{s});
  hold(ax, 'on');
  v = mae{s};
  % reference lines
  ye = v(ref('BurstNet')); ym = v(ref('MLFQ-style'));
  plot(ax, [xfresh - 0.5, 10.5], [ye ye], '-', 'Color', S.ink, 'LineWidth', 0.75);
  plot(ax, [xfresh - 0.5, 10.5], [ym ym], '--', 'Color', S.aqua, 'LineWidth', 1);
  ph = zeros(1, rows(show)); ends = zeros(1, rows(show));
  for k = 1:rows(show)
    m = strcmp(design, show{k, 1}) & strncmp(variant, 'table', 5);
    x = log2(period(m)); x(period(m) == 0) = xfresh;
    [x, o] = sort(x); y = v(m)(o);
    c = interp1(linspace(0, 1, rows(S.seq)), S.seq, show{k, 3});
    % gap between "fresh" and the first real period
    plot(ax, x(1:2), y(1:2), ':', 'Color', c, 'LineWidth', S.lw);
    ph(k) = plot(ax, x(2:end), y(2:end), '-o', 'Color', c, 'LineWidth', S.lw, ...
                 'MarkerSize', 3, 'MarkerFaceColor', c);
    plot(ax, x(1), y(1), 'o', 'Color', c, 'MarkerSize', 3, 'MarkerFaceColor', c);
    ends(k) = y(end);
  end
  pw_axes(ax, S);
  set(ax, 'XTick', xt, 'XTickLabel', xl);
  xlim(ax, [xfresh - 0.5, 10.5]);
  ylim(ax, {[0.8 1.85], [0.9 1.65]}{s});
  xlabel(ax, 'agent refresh period T (ms)', 'Color', S.ink2);
  if s == 1
    ylabel(ax, 'mean |log_2 error|  (lower is better)', 'Color', S.ink2);
    legend(ax, ph, strcat({'design '}, show(:, 2)), 'Location', 'northwest', ...
           'Box', 'off', 'TextColor', S.ink, 'FontSize', S.font - 2, ...
           'Orientation', 'horizontal', 'NumColumns', 2);
  end
  % direct labels for the reference lines (one label if they coincide)
  lab = @(y, str, va) text(ax, xfresh - 0.35, y, str, 'Color', S.ink, ...
       'FontSize', S.font - 2, 'VerticalAlignment', va);
  if abs(ye - ym) < 0.03
    lab(min(ye, ym), 'exact BurstNet ≈ MLFQ-style', 'top');
  else
    lab(ye, 'exact BurstNet', 'top');
    lab(ym, 'MLFQ-style', 'bottom');
  end
  if s == 2   % direct labels for the designs, nudged apart
    [ys, order] = sort(ends);
    for j = 2:numel(ys)
      ys(j) = max(ys(j), ys(j - 1) + 0.045);
    end
    for j = 1:numel(order)
      text(ax, 10.7, ys(j), show{order(j), 2}, 'Color', S.ink, ...
           'FontSize', S.font - 2, 'VerticalAlignment', 'middle');
    end
  end
  title(ax, panel{s}, 'Color', S.ink, 'FontWeight', 'normal');
end
pw_save(h, 'fig8_table_staleness');
