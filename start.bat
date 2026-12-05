@echo off
cd /d "%~dp0"
uv run --frozen python -m comic_api
