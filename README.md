# ForgeUI Neo TUI — Text-to-Image / Image-to-Image Terminal Client

A modern terminal (TUI) client for **Forge WebUI / SD WebUI (A1111-compatible API)** focused on the **ForgeUI Neo** model stack (Anima / Qwen and other `forge_additional_modules` families).

Write prompts, pick a checkpoint, stack LoRAs, tune sampler settings, or transform an input image — all from the terminal, no browser needed.

---

## Features

- **Dual-mode tabbed UI** — Text-to-Image and Image-to-Image in one app
- **Full parameter control from the terminal** — no code edits required
- **Model selection** — Checkpoint / Text Encoder / VAE (side-by-side on one row)
- **Dynamic data loading** — checkpoints, LoRAs, samplers, schedulers, ADetailer models fetched from the API at startup
- **Multi-line prompts** — positive / negative prompt editors (6 / 3 rows)
- **LoRA stacking** — enable any number of LoRAs with per-item weights; a subdued summary line keeps the selected LoRAs visible even when the panel is collapsed
- **Image-to-Image** — input image, denoising-strength bar, mask preview, model/VAE selection
- **Output image preview** — click any preview to view it full-screen, with a close button (Esc / `q` / button)
- **Internationalization (i18n)** — Chinese by default; automatically switches to English on non-Chinese systems; override via `.env`
- **`.env` startup config** — language, WebUI URL, output directory
- **Smart file picker** — uses the system-native OpenFileDialog when a GUI session is available, otherwise falls back to a TUI picker
- **Configuration presets** — save/load named presets as `configs/*.json` from the UI
- **Last-run memory** — parameters are automatically saved and restored on the next launch
- **Live progress** — real-time progress bar, step counter, and ETA

---

## Requirements

| Component | Minimum | Notes |
|---|---|---|
| Python | 3.10+ | tested on 3.11 |
| textual | >= 8.2.0 | TUI framework |
| httpx | >= 0.24.0 | async HTTP client |
| Pillow | >= 10.0.0 | image handling |

A running **Forge WebUI** (or any A1111-compatible backend) with:

- API enabled (`--api` flag)
- The **ADetailer** extension installed (optional; enables face/hand restoration)

Optional: `textual-fspicker` for the TUI fallback file picker (only needed when no GUI session is available).

---

## Installation

```bash
# 1. (recommended) create and activate a virtual environment
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate

# 2. install dependencies (also done automatically by the launcher scripts on first run)
python install.py

# 3. (optional) copy .env.example to .env and adjust
copy .env.example .env        # Windows
# cp .env.example .env        # Linux/macOS
```

> **First-launch dependency check:** `install.py` verifies that every package in
> `requirements.txt` is installed correctly and installs anything missing. The
> check runs only once (the result is cached in `configs/.deps_checked`, keyed by
> the requirements fingerprint). To force a re-check, run `python install.py --force`.

### Launcher scripts

| Script | Platform | Behavior |
|---|---|---|
| `run.bat` | Windows (cmd) | checks dependencies once, then starts `TUI.py` |
| `run.ps1` | Windows (PowerShell) | checks dependencies once, then starts `TUI.py` |
| `run.sh` | Linux / macOS | checks dependencies once, then starts `TUI.py` (`chmod +x run.sh` first) |

---

## Backend Setup

Start Forge WebUI with the API enabled so the client can reach it at `http://127.0.0.1:7860`:

```bash
# Windows (webui-user.bat)
set COMMANDLINE_ARGS=--api
```

The client uses the following endpoints (all under `http://127.0.0.1:7860`):

- `/sdapi/v1/options`, `/sdapi/v1/sd-models`, `/sdapi/v1/sd-modules`, `/sdapi/v1/loras`
- `/sdapi/v1/samplers`, `/sdapi/v1/schedulers`, `/sdapi/v1/refresh-checkpoints`, `/sdapi/v1/refresh-loras`
- `/sdapi/v1/txt2img`, `/sdapi/v1/img2img`, `/sdapi/v1/progress`
- `/adetailer/v1/ad_model` (requires the ADetailer extension)

> **Note:** all HTTP clients use `trust_env=False`, so localhost traffic is never routed through a system proxy.

---

## Quick Start

```bash
python TUI.py        # main program: Text-to-Image + Image-to-Image tabs
python t2i.py        # standalone Text-to-Image
python i2i.py        # standalone Image-to-Image

# or simply use a launcher (also runs the first-run dependency check):
#   Windows:  run.bat  (or  run.ps1)
#   Linux/macOS: ./run.sh
```

On startup the client connects to the API, loads models / LoRAs / samplers, restores your last-run parameters, and focuses the prompt editor.

Type a prompt and press **`Ctrl+G`** to generate. Images are saved to the `outputs/` directory, each with a sidecar `*_params.json` describing the exact parameters used. Click any preview to view it full-screen.

---

## UI Overview

```
┌─ Tabs: [Text-to-Image] [Image-to-Image] ────────────────────────────────┐
│ ╭─ T2I tab ────────────────────────╮  ╭─ I2I tab ───────────────────────╮ │
│ │ Model (Checkpoint/TE/VAE)        │  │ Positive / Negative prompt      │ │
│ │ Positive / Negative prompt       │  │ Sampler / Steps / CFG / Seed    │ │
│ │ Generation settings + HR Fix     │  │ Denoising strength bar          │ │
│ │ LoRA / ADetailer                 │  │ Model / VAE                     │ │
│ │ [Input Image] [Mask Preview]     │  │ [Pick] [Clear] [Random] [Gen]   │ │
│ ╰──────────────────────────────────╯  │ Output preview + log            │ │
│                                       ╰──────────────────────────────────╯ │
│ Output preview (click → full-screen with close) / progress / log           │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+G` | Generate (active tab) |
| `Ctrl+R` | Refresh model data from the API |
| `Ctrl+S` | Save current parameters as a config preset (T2I) |
| `Ctrl+P` | Open the command palette |
| `Ctrl+Q` | Quit (parameters are saved automatically) |
| `Esc` / `q` / close button | Close the full-screen image view |

The footer mirrors these bindings (`^g`, `^r`, `^s`, `^p`, `^q`).

---

## Internationalization

- **Default: Chinese**
- **Auto-switch:** the UI switches to English only when the system is clearly non-Chinese
  (Windows uses the system UI language; other platforms use the `LANG` locale)
- **Override via `.env`:** set `LANG=zh` or `LANG=en` (any value starting with `zh` → Chinese, anything else → English)

### `.env` options

| Key | Default | Description |
|---|---|---|
| `LANG` | *(auto)* | `zh` or `en` |
| `SD_WEBUI_URL` | `http://127.0.0.1:7860` | WebUI API base URL |
| `OUTPUT_DIR` | `outputs` | Output directory |
| `STYLE_CONFIG` | `configs/style.json` | Path to the style configuration file |
| `SPLASH_ENABLED` / `SPLASH_SECONDS` | `true` / `2.5` | Show the ASCII logo splash screen on startup (any key skips) |
| `LOGO_COLORS` / `LOGO_ENABLED` | gradient / `true` | Startup logo gradient colors / whether to show it |
| `FONT_NAME` | *(empty)* | Terminal font name, applied best-effort via OSC 50 (only terminals that support it) |
| `UI_SCALE` | `1.0` | UI scale level (`0.8`–`1.25`; affects prompt heights, previews, paddings) |
| `ACCENT_COLOR` / `BACKGROUND_COLOR` | `#22d3ee` / `#0b1220` | Accent and background colors |
| `PANEL_COLOR` / `PANEL_ALPHA` | `#0f1626` / `60` | Panel color and opacity (%) |
| `TEXT_COLOR` | `#e2e8f0` | Base text color |
| `BACKGROUND_IMAGE` | *(empty)* | Optional semi-transparent background image path (shown behind the UI) |
| `BACKGROUND_DIM` | `0.25` | Background dimming factor (`0.05`–`1.0`; lower = darker, keeps text readable) |

### Theme & Style

The visual style is configurable through a JSON style file or the `.env` keys above:

- Copy `style.example.json` to `configs/style.json` and edit — it controls the
  startup logo/splash, font name, UI scale, colors, and background image.
- Environment variables (`.env` or system) take precedence over the JSON file.
- **Startup splash:** a full-width gradient "MoYu ForgeNeo-TUI" ASCII logo is
  shown on launch and auto-dismisses after `SPLASH_SECONDS` (or on any key).
- **Semi-transparent background image:** set `BACKGROUND_IMAGE` to an image path;
  it is dimmed by `BACKGROUND_DIM` and rendered behind the UI (panels with
  transparency let it show through).
- **Font:** `FONT_NAME` is applied best-effort through OSC 50 — only terminals
  implementing that escape sequence will change font.
- **UI scale:** `UI_SCALE` scales prompt editors, previews, and paddings. (The
  terminal font itself cannot be resized by the app.)

### Using a custom font

Two ways to bring your own font:

**1. Font file (recommended) — `FONT_FILE`**

Put a `.ttf` / `.otf` / `.ttc` file anywhere and point to it:

```bash
# .env
FONT_FILE=fonts/MyFont.ttf
```

or in `style.json`:

```json
{ "font": { "name": "", "file": "fonts/MyFont.ttf" } }
```

On startup the app will:

1. Read the font **family name** from the file (TrueType `name` table, `NameID=1`),
   falling back to the file name if it cannot be parsed;
2. **Install** it into your user font directory and register it — no admin rights
   needed:
   - Windows: `%LOCALAPPDATA%\Microsoft\Windows\Fonts` + the `HKCU` fonts registry
   - Linux: `~/.local/share/fonts` (then runs `fc-cache -f`)
   - macOS: `~/Library/Fonts`
3. Switch the terminal font via the OSC 50 escape sequence (best-effort).

Once installed, the font is available to **every application** on your system, so
you can also pick it manually in any terminal's font settings.

**2. Font name — `FONT_NAME`**

```bash
FONT_NAME=JetBrains Mono
```

This sends `ESC ] 50 ; <name> BEL` at startup. Only terminals that implement
OSC 50 (xterm, mintty, kitty, …) switch automatically.

> **Windows Terminal note:** Windows Terminal does **not** implement OSC 50 font
> switching. After the font is installed via `FONT_FILE` (or installed manually),
> select it in the terminal settings: `Profiles → Defaults → Appearance → Font
> face` (or edit `settings.json` → `"profiles.defaults.font.face"`).

---

## Configuration

All presets live in `configs/` as JSON files:

| File | Purpose |
|---|---|
| `t2i_config.json` | T2I default preset |
| `t2i_config_default.json` | Shipped default configuration |
| `last_run.json` | Auto-generated T2I last-run memory |
| `i2i_last_run.json` | Auto-generated I2I last-run memory |
| `<name>.json` | Named presets you create via the **Save** button |

---

## Project Structure

```
摸鱼ForgeNeo-TUI/
├── TUI.py                       # main program: tabs + shared infrastructure
├── t2i.py                       # Text-to-Image module (pane + standalone app)
├── i2i.py                       # Image-to-Image module (pane + standalone app)
├── install.py                   # dependency check/install (first-run, cached)
├── run.bat / run.ps1 / run.sh   # launcher scripts
├── requirements.txt             # Python dependencies
├── .env.example                 # sample startup configuration
├── style.example.json           # sample style configuration
├── configs/                     # configuration presets + style.json
└── outputs/                     # generated images + params (git-ignored)
```

---

## Troubleshooting

### "API load failed" / connection error

1. Confirm Forge WebUI is running **with `--api`**
2. Check the address (`SD_WEBUI_URL` in `.env` or `TUI.py`, default `http://127.0.0.1:7860`)
3. Localhost traffic deliberately bypasses the system proxy (`trust_env=False`)

### Model list is empty

- Press `Ctrl+R` to re-fetch checkpoints / LoRAs
- Check the Forge WebUI log for errors during `/sdapi/v1/refresh-*`

### "Stack-based buffer overflow" crash on startup (VS Code terminal)

- The app auto-detects VS Code's integrated terminal (ConPTY) and disables the Kitty keyboard protocol sequence that can trigger native crashes there. Other terminals are unaffected.

### File picker doesn't open

- A GUI session is required for the native dialog. Install `textual-fspicker` for a TUI fallback, or type the image path directly into the input if available.

---

## License

This project is provided as-is. See the repository owner for licensing details.

## Support Me
This project is free and open‑source, maintained in my spare time.
Any small support helps cover server costs and keeps ongoing development alive.
No pressure at all — starring the repository is already a great support.

[![ko‑fi](https://img.shields.io/badge/Ko‑fi‑Support‑ff5e5b?logo=ko‑fi)](https://ko‑fi.com/zqfish)

## 支持本项目
本项目为完全免费开源项目，利用个人业余时间维护开发。
如果项目对你有帮助，小额赞助可以补贴服务器开销，助力项目持续迭代。
**赞助完全自愿**，给项目点 Star ⭐，也是对开发者莫大的鼓励。

[![ko‑fi](https://img.shields.io/badge/Ko‑fi‑Support‑ff5e5b?logo=ko‑fi)](https://ko‑fi.com/zqfish)