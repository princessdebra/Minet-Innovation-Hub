# Builds a clean zip of the project that is safe to share: no .env files, no .venv, no node_modules.
# Usage: powershell -File deploy/make-share-zip.ps1 [-Out ..\Minet-Innovation-Hub-share.zip]
param([string]$Out = "..\Minet-Innovation-Hub-share.zip")
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$Out = [System.IO.Path]::GetFullPath((Join-Path $root $Out))
if (Test-Path $Out) { Remove-Item $Out }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$skipDirs = '\\(\.git|\.venv|venv|node_modules|__pycache__|\.pytest_cache|var|dist|course_sources)(\\|$)'
$zip = [System.IO.Compression.ZipFile]::Open($Out, 'Create')
try {
  Get-ChildItem -Path $root -Recurse -File -Force | ForEach-Object {
    $rel = $_.FullName.Substring($root.Path.Length + 1)
    if ("\$rel" -match $skipDirs) { return }
    if ($_.Name -eq '.env' -or $_.Name -eq '.env.local' -or $_.Extension -eq '.pyc') { return }
    [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $rel.Replace('\', '/'))
  }
} finally { $zip.Dispose() }
Write-Host "Wrote $Out (no .env files, no .venv, no node_modules)."
