$ErrorActionPreference = 'Stop'

$PythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCommand) {
    throw "Python was not found. Install Python 3.11+ from https://www.python.org/downloads/windows/ and check 'Add python.exe to PATH', then reopen PowerShell."
}

Write-Host "Creating the Sol's Macro Stats virtual environment..." -ForegroundColor Cyan
python -m venv .venv
$Python = Join-Path (Get-Location) '.venv\Scripts\python.exe'

Write-Host 'Installing Python dependencies...' -ForegroundColor Cyan
& $Python -m pip install --upgrade pip
& $Python -m pip install -r requirements.txt

if (-not (Test-Path '.env')) {
    Copy-Item '.env.example' '.env'
    Write-Host 'Created .env from .env.example. Add your bot token to .env before starting.' -ForegroundColor Yellow
} else {
    Write-Host '.env already exists; leaving it unchanged.' -ForegroundColor Green
}

Write-Host "Setup finished. Edit .env, then run .\start.ps1." -ForegroundColor Green
