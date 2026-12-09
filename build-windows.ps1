$ErrorActionPreference = 'Stop'

$PythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCommand) {
    throw "Python was not found. Install Python 3.11+ and enable 'Add python.exe to PATH'."
}

python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller

pyinstaller --noconfirm --clean --onefile --console --name SolsMacroStats `
    --add-data "config;config" `
    --add-data ".env.example;." `
    --collect-all discord `
    --collect-all aiohttp `
    --collect-all dotenv `
    bot/main.py

Write-Host "Build complete: dist\SolsMacroStats.exe" -ForegroundColor Green
