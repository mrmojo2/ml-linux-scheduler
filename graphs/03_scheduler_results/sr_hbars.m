function sr_hbars(ax, S, D, ids, M, col, scale, fmt, ref)
  % SR_HBARS  Horizontal bars, one per configuration (top to bottom = IDS):
  % bar = mean of the runs, dots = the individual runs, value printed at the
  % end of the bar. SCALE converts units (e.g. 1e-3 for µs -> ms). REF, if
  % given, is a configuration id whose mean is drawn as a dashed line.
  hold(ax, 'on');
  n = numel(ids);
  for i = 1:n
    y = n + 1 - i;
    r = sr_runs(M, ids(i), col) * scale;
    m = mean(r);
    c = S.fam(D.family(ids(i)), :);
    rectangle(ax, 'Position', [0, y - 0.32, m, 0.64], 'FaceColor', c, 'EdgeColor', 'none');
    plot(ax, r, y * ones(size(r)), 'o', 'MarkerSize', 3.5, ...
         'MarkerFaceColor', 'w', 'MarkerEdgeColor', S.ink, 'LineWidth', 0.6);
    text(ax, max([r; m]), y, ['  ' sprintf(fmt, m)], 'Color', S.ink, ...
         'FontSize', S.font - 1.5, 'VerticalAlignment', 'middle', ...
         'BackgroundColor', 'none');
  end
  if nargin >= 9 && ~isempty(ref)
    m = mean(sr_runs(M, ref, col) * scale);
    plot(ax, [m m], [0.4 n + 0.6], '--', 'Color', S.fam(1, :), 'LineWidth', 0.8);
  end
  ylim(ax, [0.4 n + 0.6]);
end
