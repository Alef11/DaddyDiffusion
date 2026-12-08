# DaddyDiffusion

A local AI image studio for Windows + NVIDIA. Download models, generate images and browse your library from a web UI. All compute runs on your own GPU.

- **Models** (downloaded from the web UI):
  - **Z-Image-Turbo**: 8 steps, photoreal, fast. Variants: BF16, INT8, NVFP4.
  - **Qwen-Image 2.1** ([Comfy-Org/Qwen-Image-2.1](https://huggingface.co/Comfy-Org/Qwen-Image-2.1)): native 4 MP, strong typography. Variants: INT8, BF16, Turbo 8-step.
  - **Qwen-Image 2.1 Uncensored Omni** ([chatrlabs](https://huggingface.co/chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized)). Variants: FP8, NVFP4, INT8. Optional 8- and 4-step turbo LoRAs.
- **Generate**: prompt and negative prompt, size presets, steps, CFG, sampler and scheduler, seed lock, batch count, turbo LoRA toggle, live step previews and a queue.
- **Gallery**: search, filter by model, favourites, full-size viewer with all parameters, and *Reuse settings*. Parameters are also embedded in every PNG.
- **System**: live GPU, VRAM, CPU and RAM charts, temperatures and power, the engine log, and a *Free VRAM* button.

## Using it

1. Download `DaddyDiffusion.exe` and double-click it.
2. On the first start it installs a private Python 3.12 with PyTorch (CUDA 13). That is a download of about 3–4 GB and takes a few minutes. Later starts take seconds.
3. Your browser opens at `http://127.0.0.1:7860`. Go to **Models** and download one. Z-Image-Turbo INT8 is a good first pick.
4. Keep the console window open while you use the app. Closing it stops everything and frees the GPU.

**Requirements:**
- Windows 10/11 x64
- An NVIDIA GPU, RTX 30-series or newer. Tuned for an RTX 5080 (16 GB): NVFP4 and FP8 run natively on RTX 50.
- NVIDIA driver **580 or newer**
- 32 GB RAM or more. 64 GB is recommended for the Qwen models, which offload through RAM.
- 30–60 GB free disk for models

**Where your files live:** everything is under `%LOCALAPPDATA%\DaddyDiffusion`:
- `data\models`: the models
- `data\outputs\YYYY-MM-DD`: your images
- `data\logs`: the logs

You can move the data folder in **Settings** (restart required). The UI is only reachable from this PC (bound to 127.0.0.1).

> The Qwen-Image 2.1 models are under the *Qwen Research License*: non-commercial use only. Z-Image-Turbo is Apache-2.0.

## How it works

```
DaddyDiffusion.exe  (Rust launcher with an embedded payload)
 ├─ unpacks the app → %LOCALAPPDATA%\DaddyDiffusion\app\<version>
 ├─ uv sync → private Python 3.12 + torch cu130 venv
 └─ python -m daddydiffusion          (FastAPI, 127.0.0.1:7860)
     ├─ serves the React UI + REST API + /api/ws live events
     ├─ model downloader (parallel HTTP range requests, resumable)
     ├─ job queue → builds ComfyUI API graphs per model
     └─ headless ComfyUI subprocess    (the GPU engine: VRAM management, FP8/NVFP4/INT8 kernels)
```

| Path | What |
|---|---|
| `backend/daddydiffusion/` | Python backend: `catalog.py` (models), `downloader.py`, `engine/` (ComfyUI process, client, workflow graphs), `jobs.py`, `gallery.py`, `monitor.py`, `app.py` |
| `frontend/` | React 19 + TypeScript + Tailwind v4 + shadcn/ui (Vite) |
| `launcher/` | Rust source of `DaddyDiffusion.exe` |
| `scripts/` | `dev.ps1`, `build.ps1`, `fetch_comfy.ps1`, `make_payload.py` |

### Adding a model

Add the files and a `ModelDef` to `backend/daddydiffusion/catalog.py`. If it needs a new graph, add a builder in `engine/workflows.py`. The UI picks it up automatically.

## Development

Needs git, [uv](https://docs.astral.sh/uv/), Node.js 20+ and, for the exe, Rust.

```powershell
cd backend; uv sync; cd ..
./scripts/dev.ps1          # backend + engine on :7860, Vite on http://localhost:5173
cd backend; uv run pytest  # backend tests
```

### Building the exe

```powershell
./scripts/build.ps1        # → dist/DaddyDiffusion.exe
```

The build vendors ComfyUI (pinned in `scripts/fetch_comfy.ps1`), builds the UI, bundles everything plus `uv.exe` into `launcher/payload/payload.zip`, and compiles the launcher with that payload embedded.
