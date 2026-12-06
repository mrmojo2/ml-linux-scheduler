function pw_save(h, name)
  % PW_SAVE  Write figures/<name>.pdf (vector, best for LaTeX/Word) and
  % figures/<name>.png (300 dpi raster).
  if ~exist('figures', 'dir')
    mkdir('figures');
  end
  print(h, fullfile('figures', [name '.pdf']), '-dpdf', '-painters');
  print(h, fullfile('figures', [name '.png']), '-dpng', '-r300');
  close(h);
  printf('  wrote figures/%s.pdf and .png\n', name);
end
