function pw_axes(ax, S)
  % PW_AXES  Apply the report style to an axes: recessive solid hairline grid,
  % grey ticks, no box, consistent font.
  set(ax, 'FontSize', S.font, 'XColor', S.ink2, 'YColor', S.ink2, ...
          'Box', 'off', 'TickDir', 'out', 'LineWidth', 0.5, ...
          'XGrid', 'on', 'YGrid', 'on', 'GridColor', S.grid, ...
          'GridAlpha', 1, 'GridLineStyle', '-', 'Layer', 'bottom');
  % Octave's default layout leaves too little room for a title above the
  % plot and the axis title below it when printing; shrink the plot area.
  p = get(ax, 'Position');
  set(ax, 'Position', [p(1) p(2) + 0.06 p(3) p(4) - 0.13]);
end
