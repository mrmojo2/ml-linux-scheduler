function sr_title(ax, S, str, unit)
  % SR_TITLE  Panel title (ink) and, if given, the unit line under the x axis.
  title(ax, str, 'Color', S.ink, 'FontWeight', 'normal', 'FontSize', S.font);
  if nargin > 3 && ~isempty(unit)
    xlabel(ax, unit, 'Color', S.ink2, 'FontSize', S.font - 1.5);
  end
end
