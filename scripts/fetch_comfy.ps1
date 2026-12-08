# Vendors the pinned ComfyUI release into backend/vendor/ComfyUI.
# Bump $ComfyVersion together with the ComfyUI requirements in backend/pyproject.toml.
$ErrorActionPreference = "Stop"
$ComfyVersion = "v0.47.5"

$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root "backend\vendor\ComfyUI"

if (Test-Path (Join-Path $target ".git")) {
    $current = git -C $target describe --tags --exact-match 2>$null
    if ($current -eq $ComfyVersion) {
        Write-Host "ComfyUI $ComfyVersion already present."
        exit 0
    }
    Write-Host "Replacing ComfyUI $current with $ComfyVersion"
    Remove-Item -Recurse -Force $target
}

New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
git -c advice.detachedHead=false clone --depth 1 --branch $ComfyVersion https://github.com/Comfy-Org/ComfyUI.git $target
if ($LASTEXITCODE -ne 0) { throw "git clone failed" }
Write-Host "ComfyUI $ComfyVersion vendored into $target"
