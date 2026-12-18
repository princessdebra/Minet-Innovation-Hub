<#
Starts everything Minet needs, skipping whatever is already running. Safe to run again.

  powershell -ExecutionPolicy Bypass -File deploy\start-stack.ps1 `
      -OpenMaicDir C:\apps\OpenMAIC -PostgresHome C:\apps\openmaic-pg

Every service listens on 127.0.0.1 only; put an HTTPS reverse proxy in front of port 8000 for people to use.
To have it start with the machine, make a Task Scheduler task: trigger "At startup", action
"powershell.exe -ExecutionPolicy Bypass -File <path>\deploy\start-stack.ps1 <your parameters>",
"Run whether user is logged on or not".

Leave out what you do not use:  -SkipVoice  -SkipOpenMaic  -SkipDatabase
Parameters can also come from the environment: MINET_OPENMAIC_DIR, MINET_POSTGRES_HOME.
#>
param(
  [string]$OpenMaicDir   = $env:MINET_OPENMAIC_DIR,     # the OpenMAIC checkout (see deploy\OPENMAIC.md)
  [string]$PostgresHome  = $env:MINET_POSTGRES_HOME,    # folder holding pgsql\ (the programs) and data\
  [switch]$SkipDatabase, [switch]$SkipVoice, [switch]$SkipOpenMaic
)

$ErrorActionPreference = 'Continue'
$backend = Split-Path -Parent $PSScriptRoot
$repo   = Split-Path -Parent $backend
$py     = Join-Path $backend '.venv\Scripts\python.exe'
$voice  = Join-Path $backend 'voice'
$logs   = Join-Path $backend 'var'
New-Item -ItemType Directory -Force $logs | Out-Null

function Test-Port([int]$port) {
  $c = New-Object System.Net.Sockets.TcpClient
  try { return $c.ConnectAsync('127.0.0.1', $port).Wait(300) -and $c.Connected } catch { return $false } finally { $c.Dispose() }
}
function Wait-Port([int]$port, [string]$name, [int]$seconds = 60) {
  for ($i = 0; $i -lt $seconds; $i++) { if (Test-Port $port) { Write-Host "  $name is up on port $port"; return $true }; Start-Sleep 1 }
  Write-Warning "$name did not start on port $port. Check its log."; return $false
}
function Step([string]$text) { Write-Host $text }

if (-not (Test-Path $py)) { Write-Error "The backend environment is missing ($py). Follow the README first."; exit 1 }

# 1. Database: the one PostgreSQL server, used by Minet and by OpenMAIC ----------
Step '1/5 PostgreSQL (Minet and OpenMAIC)'
if ($SkipDatabase) { Write-Host '  skipped' }
elseif (Test-Port 5432) { Write-Host '  already running' }
elseif ($PostgresHome -and (Test-Path (Join-Path $PostgresHome 'pgsql\bin\postgres.exe'))) {
  Remove-Item (Join-Path $PostgresHome 'data\postmaster.pid') -ErrorAction SilentlyContinue   # left behind by a power cut
  Start-Process -FilePath (Join-Path $PostgresHome 'pgsql\bin\postgres.exe') `
    -ArgumentList '-D', (Join-Path $PostgresHome 'data'), '-c', 'listen_addresses=127.0.0.1', '-p', '5432' `
    -WindowStyle Hidden -RedirectStandardError (Join-Path $logs 'postgres.err.log') -RedirectStandardOutput (Join-Path $logs 'postgres.out.log')
  [void](Wait-Port 5432 'PostgreSQL')
} else { Write-Warning 'PostgreSQL is not running and -PostgresHome was not given. Start it, or pass -PostgresHome.' }

# 3. Narration voice -----------------------------------------------------------
Step '2/5 Narration voice'
if ($SkipVoice) { Write-Host '  skipped' }
elseif (Test-Port 8880) { Write-Host '  already running' }
elseif (Test-Path (Join-Path $voice '.venv\Scripts\python.exe')) {
  Start-Process -FilePath (Join-Path $voice '.venv\Scripts\python.exe') `
    -ArgumentList '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '8880' -WorkingDirectory $voice `
    -WindowStyle Hidden -RedirectStandardError (Join-Path $logs 'voice.err.log') -RedirectStandardOutput (Join-Path $logs 'voice.out.log')
  [void](Wait-Port 8880 'Voice' 90)
} else { Write-Warning 'The voice is not set up (see voice\README.md), so narration cannot be recorded.' }

# 4. OpenMAIC ---------------------------------------------------------------------
Step '3/5 OpenMAIC (AI course generator)'
if ($SkipOpenMaic) { Write-Host '  skipped' }
elseif (Test-Port 3000) { Write-Host '  already running' }
elseif ($OpenMaicDir -and (Test-Path (Join-Path $OpenMaicDir 'package.json'))) {
  Start-Process -FilePath 'cmd.exe' -WindowStyle Hidden -WorkingDirectory $OpenMaicDir `
    -ArgumentList '/c', ('pnpm exec next start -H 127.0.0.1 -p 3000 > "' + (Join-Path $logs 'openmaic.log') + '" 2>&1')
  [void](Wait-Port 3000 'OpenMAIC' 120)
} else { Write-Warning 'OpenMAIC was not started: pass -OpenMaicDir (see deploy\OPENMAIC.md). Course generation will be unavailable.' }

# 5. Minet API -----------------------------------------------------------------------
Step '4/5 Minet API (also serves the website)'
if (Test-Port 8000) { Write-Host '  already running' }
else {
  if (-not (Test-Path (Join-Path $repo 'frontend\dist\index.html'))) {
    Write-Warning 'The website is not built (frontend\dist is missing): run "npm ci" and "npm run build" in frontend. The API will start without it.'
  }
  Start-Process -FilePath $py -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--proxy-headers' `
    -WorkingDirectory $backend -WindowStyle Hidden `
    -RedirectStandardError (Join-Path $logs 'uvicorn.err.log') -RedirectStandardOutput (Join-Path $logs 'uvicorn.out.log')
  [void](Wait-Port 8000 'Minet API')
}

# 6. Worker -----------------------------------------------------------------------------
Step '5/5 Minet worker (course generation, narration, videos, reminders)'
$running = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'app\.jobs\.worker' }
if ($running) { Write-Host '  already running' }
else {
  Start-Process -FilePath $py -ArgumentList '-m', 'app.jobs.worker' -WorkingDirectory $backend -WindowStyle Hidden `
    -RedirectStandardError (Join-Path $logs 'worker.err.log') -RedirectStandardOutput (Join-Path $logs 'worker.out.log')
  Write-Host '  worker started'
}

Write-Host ''
Write-Host 'Done. The site is on http://127.0.0.1:8000 (put an HTTPS reverse proxy in front of it).'
Write-Host "Logs: $logs"
