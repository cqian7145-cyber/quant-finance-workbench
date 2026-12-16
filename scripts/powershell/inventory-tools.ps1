$ErrorActionPreference = "Continue"
Write-Host "=== AQUILA Read-Only Tool Inventory ===" -ForegroundColor Cyan

Get-Command python, conda, uv, node, npm, pnpm, docker, git -ErrorAction SilentlyContinue |
    Select-Object Name, Source | Format-Table -AutoSize

Write-Host "--- Conda Environments ---" -ForegroundColor Yellow
conda env list 2>&1

Write-Host "--- Listening Ports (3000, 5173, 5432, 6900, 8000, 11111) ---" -ForegroundColor Yellow
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalPort -in @(3000, 5173, 5432, 6900, 8000, 11111) } |
    Select-Object LocalAddress, LocalPort, OwningProcess | Format-Table -AutoSize
