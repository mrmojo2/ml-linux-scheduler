function sr_ylabels(ax, S, D, ids, show)
  % SR_YLABELS  Configuration names as y tick labels (top to bottom = IDS).
  n = numel(ids);
  set(ax, 'YGrid', 'off', 'YTick', 1:n, 'YColor', S.ink);
  if show
    set(ax, 'YTickLabel', flipud(D.label(ids(:))));
  else
    set(ax, 'YTickLabel', {});
  end
end
