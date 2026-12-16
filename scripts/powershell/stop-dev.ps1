$ErrorActionPreference = "SilentlyContinue"
Write-Host "Stopping AQUILA local dev servers (ports 8000 & 5173)..." -ForegroundColor Yellow

foreach ($port in @(8000, 5173)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        if ($c.OwningProcess -gt 4) {
            Write-Host "Terminating PID $($c.OwningProcess) on port $port"
            Stop-Process -Id $c.OwningProcess -Force
        }
    }
}
Write-Host "AQUILA dev processes stopped." -ForegroundColor Green
