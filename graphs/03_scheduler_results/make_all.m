% MAKE_ALL  Draw every scheduler-results figure into figures/.
%
% Run from graphs/03_scheduler_results/:
%     python3 export_results.py        (reads ../../benchmark/results)
%     octave --no-gui make_all.m
addpath(fullfile('..', 'shared'));   % pw_* style helpers
if any(strcmp(available_graphics_toolkits(), 'qt'))
  graphics_toolkit('qt');
end
set(0, 'DefaultFigureVisible', 'off');
scripts = dir('fig*.m');
for i = 1:numel(scripts)
  name = scripts(i).name(1:end - 2);
  printf('%s\n', name);
  run([name '.m']);
end
printf('done: figures/ holds all figures as PDF and PNG\n');
