# ForgeUI Neo TUI — Text-to-Image Terminal Client

A modern terminal (TUI) client for **Forge WebUI / SD WebUI (A1111-compatible API)** focused on the **ForgeUI Neo** model stack (Anima / Qwen and other `forge_additional_modules` families).

Write prompts, pick a checkpoint, stack LoRAs, tune sampler settings, and fire off image generations — all from the terminal, no browser needed.

---

## Features

- **Full parameter control from the terminal** — no code edits required
- **Model selection** — Checkpoint / Text Encoder / VAE side-by-side on one row
- **Dynamic data loading** — checkpoints, LoRAs, samplers, schedulers, and ADetailer models are fetched from the API at startup
- **Positive / negative prompts** — multi-line editors (6 / 3 rows by default)
- **LoRA stacking** — enable any number of LoRAs with per-item weights; the selected LoRA list stays visible (in a subdued style) even when the LoRA panel is collapsed
- **Complete generation settings** — Steps, CFG, distilled CFG (Anima), sigma Shift, Seed, resolution presets, Batch Count / Batch Size, Width / Height, Sampler, Schedule Type
- **High-resolution fix (HR Fix)** — upscaler, scale factor, and denoising strength
- **ADetailer plugin integration** — one-click face/hand restoration with model pickers
- **Configuration presets** — save/load named presets as `configs/*.json` from the UI
- **Last-run memory** — your parameters are automatically saved to `configs/last_run.json` on exit and after every generation, then restored the next time the app starts
- **Live progress** — real-time progress bar, step counter and ETA
- **Colorful, keyboard-driven UI** — collapsible sections, high-contrast dark theme

---

## Requirements

| Component | Minimum | Notes |
|---|---|---|
| Python | 3.10+ | tested on 3.11 |
| textual | >= 8.2.0 | TUI framework |
| httpx | >= 0.24.0 | async HTTP client |
| Pillow | >= 10.0.0 | image saving |

A running **Forge WebUI** (or any A1111-compatible backend) with:

- API enabled (`--api` flag)
- The **ADetailer** extension installed (optional; enables face/hand restoration)

---

## Installation

```bash
# 1. (recommended) create and activate a virtual environment
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate

# 2. install dependencies
pip install -r requirements.txt
```

---

## Backend Setup

Start Forge WebUI with the API enabled so the client can reach it at `http://127.0.0.1:7860`:

```bash
# Windows (webui-user.bat) — set in webui-user.bat or launch args:
set COMMANDLINE_ARGS=--api
```

The client uses the following endpoints (all under `http://127.0.0.1:7860`):

- `/sdapi/v1/options` — current options & default presets
- `/sdapi/v1/sd-models` — checkpoints
- `/sdapi/v1/sd-modules` — text encoders & VAEs
- `/sdapi/v1/loras` — LoRA list
- `/sdapi/v1/samplers` , `/sdapi/v1/schedulers` — sampler / schedule lists
- `/sdapi/v1/refresh-checkpoints` , `/sdapi/v1/refresh-loras` — force a refresh on startup
- `/sdapi/v1/txt2img` — image generation
- `/sdapi/v1/progress` — live generation progress
- `/adetailer/v1/ad_model` — ADetailer models (requires the ADetailer extension)

> **Note:** all HTTP clients use `trust_env=False`, so localhost traffic is never routed through a system proxy.

---

## Quick Start

```bash
python t2i.py
```

On startup the client:

1. Connects to the API and loads models, encoders, VAEs, LoRAs, samplers, schedulers and ADetailer models
2. Restores your **last-run parameters** from `configs/last_run.json` (or falls back to the default preset)
3. Focuses the positive-prompt editor so you can start typing immediately

Type a prompt, tweak the settings, then press **`Ctrl+G`** to generate. Images are saved to the `outputs/` directory, each with a sidecar `*_params.json` describing the exact parameters used.

---

## UI Overview

```
┌─ Left panel (parameters) ────────────────┐  ┌─ Right panel (output) ──────────┐
│ ╭─ Main group ─────────────────────────╮ │  │ [ 生成图片 (Ctrl+G) ]             │
│ │ Model selection (Checkpoint/TE/VAE)  │ │  │ Status line                      │
│ │ Positive prompt (6 rows)             │ │  │ Config presets + Save            │
│ │ Negative prompt (3 rows)             │ │  │ Progress bar + ETA               │
│ │ Generation params (sampler/steps/…)  │ │  │ Output log                       │
│ │ HR Fix                               │ │  └─────────────────────────────────┘
│ ╰──────────────────────────────────────╯ │
│ ╭─ LoRA ───────────────────────────────╮ │
│ │ [LoRA checkboxes + weights]          │ │
│ ╰──────────────────────────────────────╯ │
│ Selected LoRA summary (visible when     │
│ the LoRA panel is collapsed)            │
│ ╭─ ADetailer ─────────────────────────╮ │
│ │ Face / hand restoration             │ │
│ ╰──────────────────────────────────────╯ │
└──────────────────────────────────────────┘
┌─ Bottom bar ────────────────────────────────────────────────────────────────┐
│ [ 刷新模型 (Ctrl+R) ] [ 保存配置 (Ctrl+S) ] [ 退出 (Ctrl+Q) ]                │
└──────────────────────────────────────────────────────────────────────────────┘
```

The left panel is split into three sections:

1. **Main group** — model selection, positive prompt, negative prompt, and generation parameters (including HR Fix) in a single bordered group
2. **LoRA** — collapsible list of checkboxes with weight inputs; a summary line below keeps the selected LoRAs visible even when collapsed
3. **ADetailer** — collapsible face/hand restoration controls

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+G` | Generate image |
| `Ctrl+R` | Refresh model / LoRA data from the API |
| `Ctrl+S` | Save current parameters as a config preset |
| `Ctrl+Q` | Quit (parameters are saved automatically) |

The footer also mirrors these bindings (`^g`, `^r`, `^s`, `^q`).

---

## Configuration

All presets live in `configs/` as JSON files:

| File | Purpose |
|---|---|
| `t2i_config.json` | Default preset loaded when no last-run data exists |
| `t2i_config_default.json` | Shipped default configuration (starting point) |
| `last_run.json` | **Auto-generated.** Your parameters are written here on exit and after each generation, and restored on the next launch |
| `<name>.json` | Named presets you create via the **Save** button in the UI |

### Managing presets

- **Save** — enter a name in the *"新配置名"* field (or leave it blank to overwrite the selected preset) and press the **Save** button / `Ctrl+S`
- **Load** — pick a file from the *配置预设* dropdown; the UI loads it immediately
- All scalar parameters, prompts, model choices, HR-Fix settings, ADetailer settings and enabled LoRAs (with weights) are captured

---

## Generation Parameters

| Parameter | Description |
|---|---|
| Steps | sampling steps |
| CFG | classifier-free guidance scale |
| Distilled CFG | distilled CFG scale for Anima-family models |
| Shift (sigma) | sigma shift for the sampler |
| Seed | `-1` for random |
| Resolution | one-click presets (1:1, 2:3, 3:2, …) or custom Width/Height |
| Batch Count / Batch Size | number of batches / images per batch |
| Sampler / Schedule Type | loaded dynamically from the API |
| CLIP skip | number of last CLIP layers to skip |
| HR Fix | enable hires-fix, scale, upscaler, denoising strength |
| LoRA | unlimited LoRA stacking with individual weights |
| ADetailer | face / hand restoration with model selection |

---

## Output Files

Generated images are written to `outputs/`:

```
outputs/
├── 20260805_231207_seed2352149704_1.png          # generated image
└── 20260805_231207_seed2352149704_1_params.json  # exact parameters used
```

The sidecar JSON records the prompt, negative prompt, model, sampler, scheduler, seed, dimensions, batch settings, and the `override_settings` / `alwayson_scripts` payload — enough to reproduce the image exactly.

---

## Project Structure

```
摸鱼ForgeNeo-TUI/
├── t2i.py                       # single-file application
├── requirements.txt             # Python dependencies
├── configs/                     # configuration presets
│   ├── t2i_config_default.json  # shipped default config
│   ├── t2i_config.json          # working default config
│   └── last_run.json            # auto-generated (last-run memory)
└── outputs/                     # generated images + params (git-ignored)
```

---

## Troubleshooting

### "API 加载失败" / status shows a connection error

1. Make sure Forge WebUI is running **with `--api`**
2. Confirm the client is pointing at the right address (`SD_WEBUI_URL` in `t2i.py`, default `http://127.0.0.1:7860`)
3. If you have a **system proxy** configured, note that this client deliberately bypasses proxies for localhost (`trust_env=False`) — a proxy should never be used to reach `127.0.0.1`

### Model list is empty

- Hit `Ctrl+R` to re-fetch checkpoints / LoRAs
- Check the Forge WebUI log for errors during the `/sdapi/v1/refresh-*` calls

### "请求超时" (request timeout) during generation

- Very large resolutions, high steps, or slow hardware can exceed the 20-minute client timeout — reduce the workload
- The timeout is configurable in `t2i.py` (`timeout=1200` in `_run_generation`)

### Terminal too small / layout crowded

- The UI needs roughly **95 columns × 28 rows** for a comfortable two-panel layout; maximize the terminal window

---

## License

This project is provided as-is. See the repository owner for licensing details.
