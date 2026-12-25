# MUSE SWAP Workbench

[中文文档](./README.md)

A local-first AI video character-swapping workbench built with FastAPI, React 19, SQLite, and Playwright CDP. It streamlines importing source videos, scanning candidates, building verified handoff ZIP packages, sending them to Muse via isolated browser profiles, and composing side-by-side comparison videos locally.

## Showcase

### Demo 1: Indoor Rap MV Full Recast

Left: Original | Right: Swapped (`1440×1080 @ 60fps`, 704 frames aligned)

![Before and After Demo - Rap MV](./assets/demo/iceman_preview.gif)

Original / Character Reference Sheet / Swapped Output:

![Original, Character Reference, and Swapped](./assets/demo/iceman_poster.jpg)

Full HD videos with original audio (hosted on GitHub Releases):
- [Vertical comparison (`iceman_comparison.mp4`, 4.6 MB)](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/iceman_comparison.mp4)
- [Swapped output (`iceman_swapped.mp4`, 7.8 MB)](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/iceman_swapped.mp4)
- [Original source (`iceman_original.mp4`, 24.1 MB)](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/iceman_original.mp4)

### Demo 2: Stadium Celebration (Fast Motion & Multi-Person Occlusion)

Left: Original | Right: Swapped (`1920×1080 @ 30fps`, 361 frames aligned)

![Before and After Demo - Stadium Celebration](./assets/demo/enzo_preview.gif)

![Original vs Swapped - Occlusion Frame](./assets/demo/enzo_poster.jpg)

Full HD videos with original audio (hosted on GitHub Releases):
- [Vertical comparison (`enzo_comparison.mp4`, 7.2 MB)](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/enzo_comparison.mp4)
- [Swapped output (`enzo_swapped.mp4`, 19.3 MB)](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/enzo_swapped.mp4)

## Key Features

- **Zero External Skill Dependencies**: Ships with a built-in packager (`backend/app/packager/`) covering metadata probing, scene cut detection, timestamped contact sheets, bilingual prompt templates, SHA-256 verification, and automatic `< 25 MB` bitrate fallback.
- **Pluggable Dual AI Engines**:
  - Local `agy` CLI (auto-preferred when installed, with dynamic model & reasoning-effort discovery).
  - **Direct Multimodal API**: works out of the box without any CLI via **OpenAI-compatible endpoints** (OpenAI, OpenRouter, Qwen VL, etc.) or **Google Gemini REST API**, with masked key storage and a built-in connection test button.
- **Cross-Platform Tool Detection**: FFmpeg resolves in order: `runtime/ffmpeg/` (bundled) → native `PATH` → Windows WSL fallback. Browser automation auto-detects Chrome, Chromium, or Edge.
- **Isolated Multi-Account Profiles & Editable Selectors**: Each Muse account uses its own persistent browser profile directory and pauses automatically on login or verification prompts. DOM selectors live in `data/muse_selectors.json` and can be edited live in Settings.
- **Local Privacy**: Uploaded videos, character sheets, SQLite DB, and browser profiles stay strictly inside `data/`, which is gitignored.

## Quick Start

### Option 1: Windows Portable ZIP

1. Download and extract `muse-swap-workbench-win64-portable.zip` from Releases.
2. Double-click `start.bat`. The workbench opens at `http://127.0.0.1:18765`.
3. If FFmpeg is not bundled, install FFmpeg on `PATH` or place `ffmpeg.exe` / `ffprobe.exe` inside `runtime/ffmpeg/`.

### Option 2: Run from Source

Prerequisites: Python 3.11+, Node.js 20+, `pnpm`, FFmpeg, and Chrome/Chromium/Edge.

```powershell
git clone https://github.com/xiaoAChenn/muse-swap-workbench.git
cd muse-swap-workbench

# Bootstrap .venv, install dependencies, and build frontend (Windows)
.\scripts\setup_dev.ps1

# Launch
.\start.bat
```

On macOS / Linux:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
cd frontend && pnpm install --frozen-lockfile && pnpm build && cd ..
python backend/run_server.py
```

## AI Engine Setup

Open **Accounts & Settings** in the UI:

1. **Auto (default)**: Uses local `agy` CLI if present; otherwise falls back to your configured API key.
2. **Multimodal API**: Pick **OpenAI-compatible** or **Gemini Native**, enter your Base URL, model name, and API key, click **Test Connection**, and save.
3. **`agy` CLI**: Auto-detected from `PATH`, or supply a custom executable path.

See [`.env.example`](./.env.example) for optional environment variable overrides.

## Building the Windows Portable Package

```powershell
# Standard portable ZIP (uses system FFmpeg)
.\scripts\build_portable.ps1

# Bundle local ffmpeg/ffprobe for a fully self-contained package
.\scripts\build_portable.ps1 -IncludeFFmpeg
```

The script downloads Python 3.12 Embeddable, installs `backend/requirements.txt`, builds the React frontend, and writes `release/muse-swap-workbench-win64-portable.zip`.

## License

Released under the [MIT License](./LICENSE). Ensure you have appropriate rights and comply with platform terms when editing videos or invoking third-party AI services.
