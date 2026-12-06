function [M, names] = pw_read(file)
  % PW_READ  Read a numeric CSV with a header row from data/.
  % Returns the matrix and the column names.
  path = fullfile('data', file);
  fid = fopen(path, 'r');
  if fid < 0
    error('cannot open %s: run the export script of this section first (see its README)', path);
  end
  names = strsplit(strtrim(fgetl(fid)), ',');
  fclose(fid);
  M = dlmread(path, ',', 1, 0);
end
