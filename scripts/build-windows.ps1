# Local Windows build: produces the NSIS (.exe) and MSI installers.
# Requirements (developer machine only — end users need none of these):
#   Python 3.13 + uv, Node 22 + pnpm 10, Rust stable (MSVC), WebView2 (preinstalled on Win 10/11)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Push-Location "$root\backend"
uv sync --frozen
uv run pytest -q
uv run python ..\scripts\build_sidecar.py
Pop-Location

Push-Location "$root\apps\desktop"
pnpm install --frozen-lockfile
pnpm typecheck; pnpm lint; pnpm test
pnpm tauri build
Pop-Location

Write-Host "Installers:" -ForegroundColor Green
Get-ChildItem "$root\apps\desktop\src-tauri\target\release\bundle" -Recurse -Include *.exe,*.msi | Select-Object FullName, Length
