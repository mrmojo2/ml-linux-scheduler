% FIG16_V1_VS_V2  Why our scheduler has one queue per CPU. The first version
% (v1) used one queue shared by all 8 CPUs; the second (v2, used for every
% other result) has one queue per CPU, like Linux. Both with fixed 3 ms slices.
S = pw_style();
D = sr_data();
ids = [1 8 2];
D.label{2} = 'v2: one queue per CPU';
P = {D.cpu, 4, 1, '%.0f', 'cpu: migrations', 'per 30 s run';
     D.schbench, 9, 1e-3, '%.0f ms', 'schbench: request p99', 'ms';
     D.schbench, 3, 1, '%.0f µs', 'schbench: wakeup p50', 'µs'};
h = pw_figure(S, 6);
pos = {[0.25 0.27 0.20 0.55], [0.51 0.27 0.20 0.55], [0.77 0.27 0.20 0.55]};
for k = 1:3
  ax = sr_axes(h, S, pos{k});
  sr_hbars(ax, S, D, ids, P{k, 1}, P{k, 2}, P{k, 3}, P{k, 4});
  sr_ylabels(ax, S, D, ids, k == 1);
  x = max(P{k, 1}(ismember(P{k, 1}(:, 1), ids), P{k, 2})) * P{k, 3};
  xlim(ax, [0 x * 1.55]);
  t = get(ax, 'XTick');
  set(ax, 'XTick', t([1 ceil(end / 2)]));
  sr_title(ax, S, P{k, 5}, [P{k, 6} ', lower is better']);
end
pw_save(h, 'fig16_v1_vs_v2');
