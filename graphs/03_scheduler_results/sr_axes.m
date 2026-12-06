function ax = sr_axes(h, S, pos)
  % SR_AXES  New axes at POS (normalised [x y w h]) in the report style:
  % recessive hairline grid, grey ticks, no box. Unlike pw_axes it keeps the
  % given position, so multi-panel layouts stay where they are put.
  ax = axes(h, 'Position', pos);
  set(ax, 'FontSize', S.font - 1, 'XColor', S.ink2, 'YColor', S.ink2, ...
          'Box', 'off', 'TickDir', 'out', 'LineWidth', 0.5, ...
          'XGrid', 'on', 'YGrid', 'on', 'GridColor', S.grid, ...
          'GridAlpha', 1, 'GridLineStyle', '-', 'Layer', 'bottom');
  hold(ax, 'on');
end
