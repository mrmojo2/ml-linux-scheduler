% MAKE_ALL  Generate every report figure into figures/.
%
% Run from the graphs/02_prediction_results/ directory:
%     octave --no-gui make_all.m
% (needs the CSV files in data/, made by:  python graphs/02_prediction_results/export_data.py)

addpath(fullfile('..', 'shared'));   % pw_* style helpers

if any(strcmp(available_graphics_toolkits(), 'qt'))
  graphics_toolkit('qt');                 % needed for headless printing
end
set(0, 'DefaultFigureVisible', 'off');

scripts = {'fig1_target_distribution', 'fig2_learning_curve', ...
           'fig3_predicted_vs_actual', 'fig4_error_cdf', ...
           'fig5_error_by_model', 'fig6_error_by_workload', ...
           'fig7_example_timeline', 'fig8_table_staleness'};
for i = 1:numel(scripts)
  printf('%s\n', scripts{i});
  run([scripts{i} '.m']);
end
printf('done: figures/ holds all figures as PDF and PNG\n');
