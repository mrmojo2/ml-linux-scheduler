function S = pw_style()
  % PW_STYLE  Shared colours, fonts and axis helpers for all report figures.
  %
  % Colours are a colour-blind-checked categorical palette (validated for
  % adjacent series): each model always gets the same colour in every figure.
  % Baselines that are not drawn as a series use neutral grey; BurstNet is
  % always blue so the reader can find it at a glance.

  hex = @(h) sscanf(h(2:end), '%2x%2x%2x', [1 3]) / 255;

  S.blue    = hex('#257de0');   % BurstNet
  S.orange  = hex('#f47230');   % EWMA 1/8 (classic SJF predictor)
  S.aqua    = hex('#00b894');   % MLFQ-style
  S.yellow  = hex('#f2a600');   % linear regression
  S.grey    = hex('#9c9c9c');   % other baselines
  S.ink     = hex('#191919');   % primary text / reference lines
  S.ink2    = hex('#666666');   % secondary text (ticks, axis titles)
  S.grid    = hex('#e7e7e7');   % hairline grid
  S.axis    = hex('#c2c2c2');   % axis lines

  % Scheduler-results figures colour each configuration by its family, using
  % the same hues as the prediction figures (rule = aqua, BurstNet = blue).
  % Rows are always labelled by name, so colour is never the only cue.
  S.fam = [hex('#4d4d4d');     % 1 Linux EEVDF (the reference)
           hex('#b3b3b3');     % 2 our scheduler, fixed 3 ms slices
           hex('#00b894');     % 3 "ran long" rule (MLFQ-style)
           hex('#257de0');     % 4 BurstNet slices
           hex('#9dc8f7');     % 5 agent only (dry run): BurstNet family, predictions unused
           hex('#f2a600')];    % 6 first version (one shared queue)

  % single-hue sequential ramp (light -> dark) for density plots
  ramp = ['#ffffff'; '#cce3fd'; '#9dc8f7'; '#6aabf1'; '#338ced'; ...
          '#2370cd'; '#1757ac'; '#0e3d7e'];
  R = zeros(rows(ramp), 3);
  for i = 1:rows(ramp)
    R(i, :) = hex(ramp(i, :));
  end
  S.seq = interp1(linspace(0, 1, rows(R)), R, linspace(0, 1, 256));

  S.font = 10;              % points
  S.lw = 1.5;               % line width (points)
  S.width_cm = 16;          % full text width of an A4 report
  S.height_cm = 8;

  % Remaining-burst axes are in log2(ns). These ticks label them in time units.
  S.time_ticks = log2([1e3 1e4 1e5 1e6 1e7 1e8]);
  S.time_labels = {'1 µs', '10 µs', '100 µs', '1 ms', '10 ms', '100 ms'};
  S.cap = log2(1e8);        % the 100 ms cap on the target
  S.long = log2(1e6);       % "long" = remaining >= 1 ms
end
