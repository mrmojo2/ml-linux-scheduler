function D = sr_data()
  % SR_DATA  Load every benchmark result exported by export_results.py.
  %
  % D.label{id}, D.family(id)    plain name and colour family of configuration id
  % D.cpu, D.matrix              [config run switches migrations ops_per_s]
  % D.schbench, D.mixed          [config run wakeup_p50 p90 p99 p999
  %                               request_p50 p90 p99 p999 rps]   (latencies in µs)
  fid = fopen(fullfile('data', 'configs.csv'));
  if fid < 0
    error('data/configs.csv missing: run  python3 export_results.py  first');
  end
  C = textscan(fid, '%d %s %s %d', 'Delimiter', ',', 'HeaderLines', 1, 'Whitespace', '');
  fclose(fid);
  D.name = C{2};
  D.label = C{3};
  D.family = double(C{4});
  for b = {'cpu', 'matrix', 'schbench', 'mixed'}
    D.(b{1}) = dlmread(fullfile('data', [b{1} '.csv']), ',', 1, 0);
  end
end
