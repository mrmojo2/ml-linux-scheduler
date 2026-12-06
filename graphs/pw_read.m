function [M, names] = pw_read(file)
  % PW_READ  Read a numeric CSV with a header row from data/.
  % Returns the matrix and the column names.
  path = fullfile('data', file);
  fid = fopen(path, 'r');
  if fid < 0
    error('cannot open %s: run  python graphs/export_data.py  first', path);
  end
  names = strsplit(strtrim(fgetl(fid)), ',');
  fclose(fid);
  M = dlmread(path, ',', 1, 0);
end
