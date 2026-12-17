# Local equivalent of the CI api + web jobs (Windows PowerShell 5.1+). Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File scripts\check.ps1
# Docker image build and migrations on real PostGIS are not covered; see README.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Invoke-Step([string]$Dir, [string]$Exe, [string[]]$Arguments) {
    Write-Host "==> [$Dir] $Exe $($Arguments -join ' ')" -ForegroundColor Cyan
    Push-Location (Join-Path $root $Dir)
    try {
        & $Exe @Arguments
        if ($LASTEXITCODE -ne 0) { throw "FAILED: $Exe $($Arguments -join ' ') (exit $LASTEXITCODE)" }
    } finally { Pop-Location }
}

Invoke-Step 'apps/api' 'uv' @('sync', '--frozen')
Invoke-Step 'apps/api' 'uv' @('run', 'ruff', 'check', '.')
Invoke-Step 'apps/api' 'uv' @('run', 'ruff', 'format', '--check', '.')
Invoke-Step 'apps/api' 'uv' @('run', 'mypy')
Invoke-Step 'apps/api' 'uv' @('run', 'pytest', '-q')
Invoke-Step 'apps/api' 'uv' @('run', 'alembic', 'upgrade', 'head', '--sql')
Invoke-Step 'apps/api' 'uv' @('run', 'python', '-m', 'ev_api.export_openapi', '../web/lib/openapi.json')

# Models vs. migrations drift check on a throwaway SQLite file.
$checkDb = Join-Path $env:TEMP 'ev-alembic-check.db'
Remove-Item $checkDb -ErrorAction SilentlyContinue
$env:DATABASE_URL = "sqlite:///$($checkDb -replace '\\', '/')"
try {
    Invoke-Step 'apps/api' 'uv' @('run', 'alembic', 'upgrade', 'head')
    Invoke-Step 'apps/api' 'uv' @('run', 'alembic', 'check')
} finally {
    Remove-Item Env:DATABASE_URL
    Remove-Item $checkDb -ErrorAction SilentlyContinue
}

Invoke-Step 'apps/web' 'npm.cmd' @('ci')
Invoke-Step 'apps/web' 'npm.cmd' @('run', 'lint')
Invoke-Step 'apps/web' 'npm.cmd' @('run', 'typecheck')
Invoke-Step 'apps/web' 'npm.cmd' @('run', 'build')
Invoke-Step 'apps/web' 'npm.cmd' @('run', 'gen:api')
# Regenerated in place; CI fails if the committed copies differ.

Write-Host 'All checks passed.' -ForegroundColor Green
