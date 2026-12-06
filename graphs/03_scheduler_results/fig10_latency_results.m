% FIG10_LATENCY_RESULTS  The latency-sensitive benchmarks, every configuration.
%
% Bars are the mean of 3 runs, dots the individual runs, the dashed line is
% Linux's EEVDF. Top: schbench (a busy server). Bottom: mixed (a smaller
% server next to CPU- and disk-heavy work).
S = pw_style();
D = sr_data();
ids = [1 2 3 4 5 6 7];
P = {D.schbench, 9, 1e-3, '%.0f ms', 'schbench: slowest 1% of requests', 'request p99, ms (lower is better)';
     D.schbench, 11, 1, '%.0f', 'schbench: requests completed', 'requests per second (higher is better)';
     D.mixed, 5, 1, '%.0f µs', 'mixed: slowest 1% of wakeups', 'wakeup p99, µs (lower is better)';
     D.mixed, 11, 1, '%.0f', 'mixed: requests completed', 'requests per second (higher is better)'};
pos = {[0.25 0.60 0.30 0.33], [0.665 0.60 0.30 0.33]; [0.25 0.11 0.30 0.33], [0.665 0.11 0.30 0.33]};
h = pw_figure(S, 14);
for k = 1:4
  [r, c] = deal(ceil(k / 2), mod(k - 1, 2) + 1);
  ax = sr_axes(h, S, pos{r, c});
  sr_hbars(ax, S, D, ids, P{k, 1}, P{k, 2}, P{k, 3}, P{k, 4}, 1);
  sr_ylabels(ax, S, D, ids, c == 1);
  x = max(P{k, 1}(ismember(P{k, 1}(:, 1), ids), P{k, 2})) * P{k, 3};
  xlim(ax, [0 x * 1.35]);
  t = get(ax, 'XTick');
  if numel(t) > 5
    set(ax, 'XTick', t(1:2:end));
  end
  sr_title(ax, S, P{k, 5}, P{k, 6});
end
pw_save(h, 'fig10_latency_results');
