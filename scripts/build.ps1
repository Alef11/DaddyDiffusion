# Builds dist/DaddyDiffusion.exe
# Requirements on the build machine: git, Node.js 20+, uv, Rust (cargo).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Magenta }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

Step "Vendoring ComfyUI"
& (Join-Path $PSScriptRoot "fetch_comfy.ps1")

Step "Checking Python lockfile"
Push-Location (Join-Path $root "backend")
uv lock --check; Check "uv lock --check (run 'uv lock' in backend/ after changing pyproject.toml)"
Pop-Location

Step "Building web UI"
Push-Location (Join-Path $root "frontend")
npm ci; Check "npm ci"
npm run build; Check "npm run build"
Pop-Location

Step "Bundling payload"
$uv = (Get-Command uv).Source
uv run --no-project --python 3.12 python (Join-Path $PSScriptRoot "make_payload.py") $uv; Check "make_payload"

Step "Compiling launcher"
Push-Location (Join-Path $root "launcher")
cargo build --release; Check "cargo build"
Pop-Location

$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Force $dist | Out-Null
Copy-Item (Join-Path $root "launcher\target\release\DaddyDiffusion.exe") $dist -Force
$size = [math]::Round((Get-Item (Join-Path $dist "DaddyDiffusion.exe")).Length / 1MB, 1)
Write-Host "`nDone: dist\DaddyDiffusion.exe ($size MB)" -ForegroundColor Green
