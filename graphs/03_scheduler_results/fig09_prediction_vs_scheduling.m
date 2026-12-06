% FIG09_PREDICTION_VS_SCHEDULING  The project's result in one picture.
%
% Left: offline prediction error on the test set (from the prediction study,
% ../02_prediction_results/data/metrics.csv): BurstNet predicts far better
% than the "ran long, runs long" rule. Right: the same two predictors used as
% time slices in our scheduler, against fixed 3 ms slices, on schbench. The
% dashed line is Linux's EEVDF.
S = pw_style();
D = sr_data();
fid = fopen(fullfile('..', '02_prediction_results', 'data', 'metrics.csv'));
if fid < 0
  error('needs ../02_prediction_results/data/metrics.csv (run that section''s export_data.py)');
end
C = textscan(fid, '%s %f %f %f %f %f', 'Delimiter', ',', 'HeaderLines', 1);
fclose(fid);
err = [C{2}(strcmp(C{1}, 'MLFQ-style')), C{2}(strcmp(C{1}, 'BurstNet'))];

h = pw_figure(S, 6.5);
ax = sr_axes(h, S, [0.20 0.24 0.25 0.58]);
names = {'''ran long'' rule', 'BurstNet'};
cols = [S.fam(3, :); S.fam(4, :)];
for i = 1:2
  y = 3 - i;
  rectangle(ax, 'Position', [0, y - 0.3, err(i), 0.6], 'FaceColor', cols(i, :), 'EdgeColor', 'none');
  text(ax, err(i), y, sprintf('  %.2f', err(i)), 'Color', S.ink, 'FontSize', S.font - 1.5, ...
       'VerticalAlignment', 'middle');
end
set(ax, 'YGrid', 'off', 'YTick', 1:2, 'YTickLabel', fliplr(names), 'YColor', S.ink);
xlim(ax, [0 2]); ylim(ax, [0.4 2.6]);
sr_title(ax, S, 'before: prediction error', 'mean |log_2 error|, all test enqueues (lower is better)');

ax = sr_axes(h, S, [0.67 0.24 0.25 0.58]);
ids = [2 3 5];
sr_hbars(ax, S, D, ids, D.schbench, 9, 1e-3, '%.0f ms', 1);
sr_ylabels(ax, S, D, ids, true);
xlim(ax, [0 125]);
sr_title(ax, S, 'after: slowest 1% of requests', 'request p99, ms (lower is better)');
pw_save(h, 'fig09_prediction_vs_scheduling');
