Set-Location $PSScriptRoot
uv run --frozen python -m comic_api
exit $LASTEXITCODE
