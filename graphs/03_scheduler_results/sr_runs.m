function v = sr_runs(M, id, col)
  % SR_RUNS  The values of column COL for every run of configuration ID.
  v = M(M(:, 1) == id, col);
end
