$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  SJ88 AutoCute Studio WebApp (TTS-Only + Kinetic Motion)" -ForegroundColor Yellow
Write-Host "  URL: http://127.0.0.1:8888" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan
py -3.11 WebApp/app.py --host 127.0.0.1 --port 8888
