$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path "$root\.venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment (.venv)..." -ForegroundColor Cyan
    python -m venv "$root\.venv"
}

Write-Host "Installing backend dependencies..." -ForegroundColor Cyan
& "$root\.venv\Scripts\python.exe" -m pip install --upgrade pip
& "$root\.venv\Scripts\python.exe" -m pip install -r "$root\backend\requirements.txt"

Write-Host "Installing frontend dependencies & building dist..." -ForegroundColor Cyan
Push-Location "$root\frontend"
pnpm install --frozen-lockfile
pnpm build
Pop-Location

Write-Host "Done! Run .\start.bat to launch MUSE SWAP Workbench." -ForegroundColor Green
