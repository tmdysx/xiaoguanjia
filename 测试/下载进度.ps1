$parts = Get-ChildItem D:\Ollama\models\blobs -Filter '*-partial-*' -ErrorAction SilentlyContinue
$parts | Group-Object { $_.Name.Substring(7,12) } | ForEach-Object {
  $done = 0; $total = 0
  $_.Group | ForEach-Object { $j = Get-Content $_.FullName -Raw | ConvertFrom-Json; $done += $j.Completed; $total += $j.Size }
  "{0}  {1:N0} / {2:N0} MB  ({3:P0})" -f $_.Name, ($done/1MB), ($total/1MB), ($done/$total)
}
