$ErrorActionPreference = 'Stop'

if (-not (Test-Path '.venv\Scripts\python.exe')) {
    throw 'Virtual environment not found. Run .\setup.ps1 first.'
}
if (-not (Test-Path '.env')) {
    throw '.env not found. Run .\setup.ps1, then add your Discord bot token to .env.'
}

& '.\.venv\Scripts\python.exe' -m bot.main
