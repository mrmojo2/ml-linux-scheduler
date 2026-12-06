function h = pw_figure(S, height_cm)
  % PW_FIGURE  New invisible figure sized for the report (full text width).
  if nargin < 2
    height_cm = S.height_cm;
  end
  h = figure('Visible', 'off', 'Color', 'w', 'Units', 'centimeters', ...
             'Position', [1 1 S.width_cm height_cm]);
  % The printed size comes from the paper settings, not the screen size.
  set(h, 'PaperUnits', 'centimeters', 'PaperOrientation', 'portrait', ...
         'PaperPositionMode', 'manual', ...
         'PaperSize', [S.width_cm height_cm] + 0.05, ...   % margin for unit rounding
         'PaperPosition', [0 0 S.width_cm height_cm]);
end
