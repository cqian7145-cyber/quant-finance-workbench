param(
    [string]$BackupRoot = ""
)
$ErrorActionPreference = "Stop"
$Root = Resolve-Path "$PSScriptRoot\..\.."
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
if (-not $BackupRoot) {
    $BackupRoot = Join-Path $Root "backups\aquila-backup-$Stamp"
}
New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null

Write-Host "Creating AQUILA research asset backup at $BackupRoot ..." -ForegroundColor Cyan

$SqliteDb = Join-Path $Root "data\aquila_local.sqlite3"
if (Test-Path $SqliteDb) {
    Copy-Item $SqliteDb (Join-Path $BackupRoot "aquila_local.sqlite3") -Force
}

foreach ($sub in @("data\gold", "data\artifacts\reports", "data\artifacts\backtests", "apps\api\alembic")) {
    $src = Join-Path $Root $sub
    if (Test-Path $src) {
        $dst = Join-Path $BackupRoot $sub
        New-Item -ItemType Directory -Force -Path (Split-Path $dst -Parent) | Out-Null
        Copy-Item $src $dst -Recurse -Force
    }
}

Write-Host "Backup completed successfully: $BackupRoot" -ForegroundColor Green
