param([switch]$Dev)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "Install uv before running this script" }
if ($Dev) { uv sync --frozen } else { uv sync --frozen --no-dev }
if ($LASTEXITCODE) { throw "Dependency synchronization failed" }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Write-Host "Edit .env for your local Qwen services, then run ./start.ps1"
