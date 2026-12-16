$ErrorActionPreference = "Stop"
$Root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $Root

Write-Host "=== AQUILA Local Workstation Startup ===" -ForegroundColor Cyan
$env:PYTHONPATH = "$Root;$Root\apps\api"

Write-Host "[1/2] Starting AQUILA FastAPI Backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process -FilePath "$Root\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" `
    -WorkingDirectory "$Root\apps\api" `
    -WindowStyle Minimized

Write-Host "[2/2] Starting AQUILA React Workstation on http://127.0.0.1:5173 ..." -ForegroundColor Green
Start-Process -FilePath "pnpm.cmd" `
    -ArgumentList "--filter", "@aquila/web", "dev", "--host", "127.0.0.1", "--port", "5173" `
    -WorkingDirectory "$Root" `
    -WindowStyle Minimized

Write-Host "AQUILA started: Web -> http://127.0.0.1:5173 | API -> http://127.0.0.1:8000/api/v1/health" -ForegroundColor Cyan
