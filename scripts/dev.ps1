# Development mode: backend on :7860 (with the real ComfyUI engine) + Vite dev server on :5173.
# Open http://localhost:5173. Ctrl+C in this window stops both.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

& (Join-Path $PSScriptRoot "fetch_comfy.ps1")

Push-Location (Join-Path $root "frontend")
if (-not (Test-Path node_modules)) { npm install }
$vite = Start-Process -PassThru -NoNewWindow npm -ArgumentList "run", "dev"
Pop-Location

try {
    Push-Location (Join-Path $root "backend")
    uv run python -m daddydiffusion --dev @args
} finally {
    Pop-Location
    if ($vite -and -not $vite.HasExited) { taskkill /PID $vite.Id /T /F | Out-Null }
}
