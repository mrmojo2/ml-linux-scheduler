% FIG12_OVERHEAD_VS_PREDICTION  Separating the cost of running the agent from
% the effect of using its predictions. Three configurations of our scheduler:
%   fixed 3 ms           no agent, no predictions
%   agent only (dry run) the agent runs and computes everything, but the
%                        scheduler ignores it and uses 3 ms
%   BurstNet             the agent runs and its predictions set the slices
% fixed -> agent only = the agent's overhead; agent only -> BurstNet = the
% effect of the predictions themselves.
S = pw_style();
D = sr_data();
ids = [2 7 5];
P = {D.mixed, 5, 1, '%.0f µs', 'mixed: slowest 1% of wakeups', 'wakeup p99, µs (lower is better)';
     D.mixed, 11, 1, '%.0f', 'mixed: requests completed', 'requests per second (higher is better)';
     D.schbench, 9, 1e-3, '%.0f ms', 'schbench: slowest 1% of requests', 'request p99, ms (lower is better)';
     D.schbench, 11, 1, '%.0f', 'schbench: requests completed', 'requests per second (higher is better)'};
pos = {[0.25 0.62 0.30 0.27], [0.665 0.62 0.30 0.27]; [0.25 0.13 0.30 0.27], [0.665 0.13 0.30 0.27]};
h = pw_figure(S, 11);
for k = 1:4
  [r, c] = deal(ceil(k / 2), mod(k - 1, 2) + 1);
  ax = sr_axes(h, S, pos{r, c});
  sr_hbars(ax, S, D, ids, P{k, 1}, P{k, 2}, P{k, 3}, P{k, 4});
  sr_ylabels(ax, S, D, ids, c == 1);
  x = max(P{k, 1}(ismember(P{k, 1}(:, 1), ids), P{k, 2})) * P{k, 3};
  xlim(ax, [0 x * 1.4]);
  t = get(ax, 'XTick');
  if numel(t) > 5
    set(ax, 'XTick', t(1:2:end));
  end
  sr_title(ax, S, P{k, 5}, P{k, 6});
end
pw_save(h, 'fig12_overhead_vs_prediction');
