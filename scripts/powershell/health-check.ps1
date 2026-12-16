param(
    [string]$ApiBase = "http://127.0.0.1:8000"
)
$ErrorActionPreference = "Stop"

Write-Host "Checking AQUILA API Health ($ApiBase/api/v1/health)..." -ForegroundColor Cyan
$health = Invoke-RestMethod -Uri "$ApiBase/api/v1/health" -Method Get -TimeoutSec 5
$health | ConvertTo-Json -Depth 5

Write-Host "`nChecking External Tool Integrations ($ApiBase/api/v1/integrations)..." -ForegroundColor Cyan
$integrations = Invoke-RestMethod -Uri "$ApiBase/api/v1/integrations" -Method Get -TimeoutSec 15
$integrations.integrations | Select-Object code, priority, status, version | Format-Table -AutoSize
