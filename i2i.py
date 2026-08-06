#!/usr/bin/env python
"""
ForgeUI Neo TUI — 图生图模块 (Image-to-Image)
============================================
被主程序 TUI.py 作为 Tab 嵌入, 也可独立运行 (python i2i.py).

界面参考 ForgeUI Neo 的图生图布局:
  左侧: 提示词 / 采样参数 / 重绘幅度滑块 / 模型 / 按钮行 / 输入图与蒙版预览
  右侧: 输出图像预览 / 耗时信息 / 输出日志
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import random
from datetime import datetime
from io import BytesIO
from typing import Any

import httpx
from PIL import Image

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.reactive import reactive
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    ProgressBar,
    RichLog,
    Select,
    Static,
    TextArea,
)

from TUI import (
    APP_CSS,
    API_BASE,
    CONFIG_DIR,
    DEFAULT_NEG_PROMPT,
    DEFAULT_PROMPT,
    FALLBACK_SAMPLERS,
    I2I_LAST_CONFIG,
    BackgroundImage,
    ImagePreview,
    OUTPUT_DIR,
    OUTPUT_FORMAT,
    PIL_FORMAT,
    SDClient,
    SD_WEBUI_URL,
    SplashScreen,
    _ClipboardMixin,
    _apply_terminal_font,
    _pick_driver_class,
    compute_css_variables,
    get_style_config,
    pick_image_file,
    tr,
    trf,
)

# ════════════════════════════════════════════════════════════
# 图生图面板 CSS (作用域限定在 #i2i-pane 内)
# ════════════════════════════════════════════════════════════

def _denoise_bar(value: float) -> str:
    """渲染 0~1 的装饰条: ○───●────○ (● 为当前位置)"""
    n = 26
    value = max(0.0, min(1.0, value))
    pos = int(round(value * (n - 1)))
    left = "\u2500" * pos
    right = "\u2500" * (n - 1 - pos)
    return f"\u25cb{left}\u25cf{right}\u25cb"

I2I_CSS = """
#i2i-pane {
    height: 1fr;
    width: 100%;
}

#i2i-pane #i2i-main {
    height: 1fr;
}

/* ── 左: 参数列 ── */
#i2i-pane #i2i-left {
    width: 46%;
    height: 100%;
    border: solid #1e293b;
    background: $panel $alpha;
    padding: 0 1;
    overflow-y: auto;
    overflow-x: hidden;
    scrollbar-size: 1 1;
    scrollbar-color: $accent #0f172a;
}
#i2i-pane #i2i-left TextArea {
    width: 100%;
}
#i2i-pane #i2i-prompt {
    height: $prompt_h;
}
#i2i-pane #i2i-neg {
    height: $neg_h;
}
#i2i-pane .i2i-grid {
    grid-size: 2;
    grid-gutter: 1 1;
    height: auto;
}
#i2i-pane .i2i-cell {
    height: auto;
}
#i2i-pane .i2i-cell Input,
#i2i-pane .i2i-cell Select {
    width: 100%;
}
#i2i-pane #i2i-denoise {
    margin-top: 1;
    width: 10;
}
#i2i-pane #i2i-denoise-bar {
    height: 1;
    color: #22d3ee;
    text-style: bold;
    margin-left: 1;
}
#i2i-pane .i2i-denoise-row {
    height: 3;
    align: left middle;
    margin-bottom: 1;
}
#i2i-pane .i2i-btn-row {
    height: auto;
    margin-top: 1;
    margin-bottom: 1;
}
#i2i-pane .i2i-btn-row Button {
    width: 1fr;
    margin: 0 1;
}
#i2i-pane #i2i-generate {
    background: #10b981;
    color: #052e22;
    text-style: bold;
    border: round #34d399;
}
#i2i-pane #i2i-generate:disabled {
    background: #1e293b;
    color: #64748b;
    border: round #334155;
}
#i2i-pane .i2i-canvas-row {
    height: auto;
    margin-bottom: 1;
}
#i2i-pane .i2i-canvas {
    width: 1fr;
    height: $i2i_canvas_h;
    margin-right: 1;
}
#i2i-pane #i2i-mask-preview {
    margin-right: 0;
}
#i2i-pane #i2i-wh {
    height: 1;
    color: #94a3b8;
}

/* ── 右: 输出列 ── */
#i2i-pane #i2i-right {
    width: 54%;
    height: 100%;
    border: solid #1e293b;
    padding: 0 1;
}
#i2i-pane #i2i-output-preview {
    height: $i2i_preview_h;
    margin-top: 1;
}
#i2i-pane #i2i-info {
    height: 1;
    color: #94a3b8;
    text-style: italic;
    margin-top: 1;
}
#i2i-pane #i2i-progress {
    width: 100%;
    margin-top: 1;
}
#i2i-pane #i2i-log {
    height: 1fr;
    border: solid #1e293b;
    background: #0d1526;
    margin-top: 1;
    padding: 0 1;
}
"""


# ════════════════════════════════════════════════════════════
# 图生图面板
# ════════════════════════════════════════════════════════════


class I2IPane(Vertical):
    """图生图 (img2img) 面板: 左侧参数 + 输入图/蒙版, 右侧输出预览."""

    BINDINGS = [
        Binding("ctrl+g", "generate", "生成"),
        Binding("ctrl+r", "refresh", "刷新"),
    ]

    generating = reactive(False)
    progress_pct = reactive(0.0)

    # ── API 数据 ──
    _checkpoints: list[dict[str, Any]] = []
    _vaes: list[dict[str, Any]] = []
    _text_encoders: list[dict[str, Any]] = []
    _samplers: list[str] = list(FALLBACK_SAMPLERS)
    _families: dict[str, str] = {}
    _preset: str = "sd"
    _poll_task: asyncio.Task | None = None
    _gen_task: asyncio.Task | None = None

    # ── 输入图状态 ──
    _input_image: Image.Image | None = None
    _input_b64: str = ""

    # ── 组件引用 ──
    output_log: RichLog
    status_display: Static
    input_preview: ImagePreview
    mask_preview: ImagePreview
    output_preview: ImagePreview
    info_display: Static
    progress_bar: ProgressBar
    generate_btn: Button

    def compose(self) -> ComposeResult:
        with Horizontal(id="i2i-main"):
            # ────── 左: 参数列 ──────
            with VerticalScroll(id="i2i-left"):
                yield Label(tr("正向提示词"), classes="sec-label")
                yield TextArea(DEFAULT_PROMPT, id="i2i-prompt")
                yield Label(tr("反向提示词"), classes="sec-label")
                yield TextArea(DEFAULT_NEG_PROMPT, id="i2i-neg")

                yield Label(tr("采样器"), classes="sec-label")
                with Grid(classes="i2i-grid"):
                    with Vertical(classes="i2i-cell"):
                        yield Label(tr("采样器"), classes="param-label")
                        yield Select([(s, s) for s in self._samplers], id="i2i-sampler", value="DPM++ 2M", allow_blank=False)
                    with Vertical(classes="i2i-cell"):
                        yield Label(tr("步数"), classes="param-label")
                        yield Input("28", id="i2i-steps", type="integer")
                    with Vertical(classes="i2i-cell"):
                        yield Label("CFG", classes="param-label")
                        yield Input("7.0", id="i2i-cfg", type="number")
                    with Vertical(classes="i2i-cell"):
                        yield Label(tr("种子"), classes="param-label")
                        yield Input("-1", id="i2i-seed", type="integer")

                yield Label(tr("重绘幅度"), classes="sec-label")
                with Horizontal(classes="i2i-denoise-row"):
                    yield Input("0.60", id="i2i-denoise", type="number")
                    yield Static(_denoise_bar(0.60), id="i2i-denoise-bar")

                yield Label(tr("模型选择"), classes="sec-label")
                with Grid(classes="i2i-grid"):
                    with Vertical(classes="i2i-cell"):
                        yield Label(tr("主模型"), classes="param-label")
                        yield Select([("", tr("加载中..."))], id="i2i-checkpoint", allow_blank=False)
                    with Vertical(classes="i2i-cell"):
                        yield Label("VAE", classes="param-label")
                        yield Select([("", tr("自动 / 无"))], id="i2i-vae", allow_blank=False)

                with Horizontal(classes="i2i-btn-row"):
                    yield Button(tr("选择图片"), id="i2i-pick")
                    yield Button(tr("清空"), id="i2i-clear")
                    yield Button(tr("随机种子"), id="i2i-random")
                    yield Button(tr("生成"), id="i2i-generate")

                with Horizontal(classes="i2i-canvas-row"):
                    with Vertical():
                        yield Label(tr("输入图像"), classes="sec-label")
                        yield ImagePreview(tr("无预览"), id="i2i-input-preview", classes="i2i-canvas", max_w=24, max_h=9)
                    with Vertical():
                        yield Label(tr("蒙版预览"), classes="sec-label")
                        yield ImagePreview(tr("无预览"), id="i2i-mask-preview", classes="i2i-canvas", max_w=24, max_h=9)

                with Horizontal():
                    yield Static("", id="i2i-wh")
                    yield Select([(tr("整张图片"), "whole")], prompt=tr("蒙版模式"), id="i2i-mask-mode", value="whole", allow_blank=False)

            # ────── 右: 输出列 ──────
            with Vertical(id="i2i-right"):
                yield Label(tr("输出图像预览"), classes="panel-title")
                yield ImagePreview(tr("无预览"), id="i2i-output-preview", max_w=56, max_h=42)
                yield Static("", id="i2i-info")
                yield Label(tr("生成进度"), classes="panel-title")
                yield ProgressBar(id="i2i-progress", total=100, show_eta=False)
                yield Label(tr("输出日志"), classes="panel-title")
                yield RichLog(id="i2i-log", highlight=True, markup=True, wrap=True)

    # ═══════════════════════════════════════════════════════
    # 生命周期
    # ═══════════════════════════════════════════════════════

    async def on_mount(self) -> None:
        self.output_log = self.query_one("#i2i-log", RichLog)
        self.status_display = self.query_one("#i2i-info", Static)
        self.input_preview = self.query_one("#i2i-input-preview", ImagePreview)
        self.mask_preview = self.query_one("#i2i-mask-preview", ImagePreview)
        self.output_preview = self.query_one("#i2i-output-preview", ImagePreview)
        self.info_display = self.query_one("#i2i-info", Static)
        self.progress_bar = self.query_one("#i2i-progress", ProgressBar)
        self.generate_btn = self.query_one("#i2i-generate", Button)
        self._update_denoise_bar()

        self.output_log.write("[bold cyan]ForgeUI Neo 图生图 TUI 已启动[/]")
        self.output_log.write(f"  API: {API_BASE}")
        self.output_log.write(f"  {tr('输出目录')}: {os.path.abspath(OUTPUT_DIR)}")
        self.output_log.write("---")

        try:
            self.query_one("#i2i-prompt", TextArea).focus()
        except Exception:
            pass
        self.load_api_data()

    def on_unmount(self) -> None:
        if self._poll_task:
            self._poll_task.cancel()
        if self._gen_task:
            self._gen_task.cancel()
        self._save_last_config()

    def watch_generating(self, value: bool) -> None:
        self.generate_btn.disabled = value
        self.generate_btn.label = tr("生成中...") if value else tr("生成")

    def watch_progress_pct(self, value: float) -> None:
        self.progress_bar.progress = value

    # ═══════════════════════════════════════════════════════
    # API 数据加载
    # ═══════════════════════════════════════════════════════

    @work(exclusive=True, group="api")
    async def load_api_data(self) -> None:
        try:
            self.output_log.write(f"[dim]{tr('正在加载模型数据...')}[/]")
            async with SDClient(SD_WEBUI_URL, timeout=20) as client:
                http = client.http
                for ep in ("/sdapi/v1/refresh-checkpoints",):
                    try:
                        await http.post(ep)
                    except Exception:
                        pass
                opts, models, modules, samplers = await asyncio.gather(
                    client.get_json("/sdapi/v1/options", {}),
                    client.get_json("/sdapi/v1/sd-models", []),
                    client.get_json("/sdapi/v1/sd-modules", []),
                    client.get_json("/sdapi/v1/samplers", []),
                )

            self._checkpoints = models or []
            self._defaults = opts or {}
            if samplers:
                self._samplers = [s.get("name") for s in samplers if s.get("name")]
            self._text_encoders, self._vaes = self._split_modules(modules)
            self._families = {
                k.replace("forge_checkpoint_", ""): v
                for k, v in (opts or {}).items()
                if k.startswith("forge_checkpoint_") and v
            }
            self._preset = str((opts or {}).get("forge_preset", "sd") or "sd")

            self._populate_selects(opts or {})
            self.output_log.write(
                f"[green]OK[/] {trf('加载完成: {} 模型, {} VAE, {} 采样器', len(self._checkpoints), len(self._vaes), len(self._samplers))}"
            )
            if not self._restore_last_config():
                pass
            self.output_log.write("---")
            self.output_log.write(f"[dim]{tr('参数已就绪')}[/]")
        except Exception as e:
            self.output_log.write(f"[red]{tr('API 加载失败, 请检查服务是否启动')}: {e}[/]")
            self.status_display.update(tr("API 加载失败, 请检查服务是否启动"))
        finally:
            pass

    def _split_modules(self, modules: list) -> tuple[list, list]:
        text_encoders: list[dict[str, Any]] = []
        vaes: list[dict[str, Any]] = []
        for m in modules or []:
            fn = str(m.get("filename", "")).lower()
            name = m.get("model_name", "")
            if not name:
                continue
            if "\\text_encoder\\" in fn or "/text_encoder/" in fn:
                text_encoders.append(m)
            elif "\\vae\\" in fn or "/vae/" in fn:
                vaes.append(m)
        return text_encoders, vaes

    def _populate_selects(self, opts: dict) -> None:
        ckpt = self.query_one("#i2i-checkpoint", Select)
        ckpt_opts = []
        for m in self._checkpoints:
            fname = os.path.basename(str(m.get("filename", "")))
            ckpt_opts.append((fname, fname))
        if ckpt_opts:
            ckpt.set_options(ckpt_opts)
        else:
            ckpt.set_options([("", tr("无可用模型"))])
        current = str(opts.get("sd_model_checkpoint", "") or "")
        try:
            ckpt.value = current
        except Exception:
            if ckpt_opts:
                ckpt.value = ckpt_opts[0][0]
        ckpt.prompt = tr("主模型")

        vae = self.query_one("#i2i-vae", Select)
        vae_opts = [("", tr("自动 / 无"))] + [
            (os.path.basename(str(m.get("filename", ""))), m.get("model_name", "?"))
            for m in self._vaes
        ]
        vae.set_options(vae_opts)
        try:
            vae.value = ""
        except Exception:
            pass
        vae.prompt = "VAE"

        self.query_one("#i2i-sampler", Select).set_options([(s, s) for s in self._samplers])

    # ═══════════════════════════════════════════════════════
    # 输入图处理
    # ═══════════════════════════════════════════════════════

    def _set_input_image(self, path: str) -> None:
        try:
            img = Image.open(path)
            img.load()
        except Exception as e:
            self.output_log.write(f"[red]{tr('无法读取图片')} {path}: {e}[/]")
            return
        self._input_image = img.convert("RGB")
        buf = BytesIO()
        self._input_image.save(buf, format="PNG")
        self._input_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        w, h = self._input_image.size
        self.input_preview.set_image(self._input_image)
        # 蒙版预览 v1: 整张图片模式, 直接显示输入图
        self.mask_preview.set_image(self._input_image)
        self.query_one("#i2i-wh", Static).update(f"W:{w}  H:{h}")
        self.output_log.write(f"[green]{tr('已载入输入图')}: {path} ({w}x{h})[/]")

    def _clear_input(self) -> None:
        self._input_image = None
        self._input_b64 = ""
        self.input_preview.set_image(None)
        self.mask_preview.set_image(None)
        self.query_one("#i2i-wh", Static).update("")
        self.output_log.write(f"[dim]{tr('已清空输入图')}[/]")

    # ═══════════════════════════════════════════════════════
    # 事件 / 快捷键
    # ═══════════════════════════════════════════════════════

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn = event.button.id
        if btn == "i2i-pick":
            self._pick_image()
        elif btn == "i2i-clear":
            self._clear_input()
        elif btn == "i2i-random":
            self.query_one("#i2i-seed", Input).value = str(random.randint(0, 2**31 - 1))
        elif btn == "i2i-generate":
            self.action_generate()

    def on_input_changed(self, event: Input.Changed) -> None:
        inp = event.input
        if inp.id == "i2i-denoise":
            self._update_denoise_bar()

    def _update_denoise_bar(self) -> None:
        try:
            v = float(self.query_one("#i2i-denoise", Input).value)
            self.query_one("#i2i-denoise-bar", Static).update(_denoise_bar(v))
        except (ValueError, TypeError):
            pass

    def _pick_image(self) -> None:
        path = pick_image_file()
        if not path:
            self.output_log.write("[yellow]" + tr("未选择文件 (可在无 GUI 环境手动改代码或使用 fspicker)") + "[/]")
            return
        self._set_input_image(path)

    def action_generate(self) -> None:
        self._gen_task = asyncio.create_task(self._run_generation())

    def action_refresh(self) -> None:
        self.load_api_data()

    # ═══════════════════════════════════════════════════════
    # 生成
    # ═══════════════════════════════════════════════════════

    async def _run_generation(self) -> None:
        if self.generating:
            return
        if not self._input_image:
            self.output_log.write(f"[yellow]{tr('请先选择输入图片')}[/]")
            return
        payload = self._build_payload()
        if payload is None:
            return

        self.generating = True
        self.progress_pct = 0.0
        self.progress_bar.progress = 0
        self.output_log.write(f"[bold cyan]{tr('开始生成图片...')}[/]")
        self.output_log.write("---")

        try:
            async with SDClient(SD_WEBUI_URL, timeout=1200) as client:
                http = client.http
                self._poll_task = asyncio.create_task(self._poll_progress(http))
                try:
                    response = await http.post("/sdapi/v1/img2img", json=payload)
                finally:
                    if self._poll_task:
                        self._poll_task.cancel()
                        self._poll_task = None

                if response.status_code != 200:
                    self.output_log.write(f"[red]{tr('请求失败')}: HTTP {response.status_code}[/]")
                    self.output_log.write(f"[red]{response.text[:500]}[/]")
                    return

                result = response.json()
                await self._process_results(result, payload)

        except asyncio.CancelledError:
            self.output_log.write(f"[yellow]{tr('生成被取消')}[/]")
        except httpx.TimeoutException:
            self.output_log.write(f"[red]{tr('请求超时, 请检查尺寸/步数是否过大')}[/]")
        except httpx.ConnectError:
            self.output_log.write(f"[red]{tr('无法连接')} {SD_WEBUI_URL}[/]")
        except Exception as exc:
            self.output_log.write(f"[red]{tr('发生错误')}: {exc}[/]")
        finally:
            self.generating = False

    def _detect_preset(self, ckpt_basename: str) -> str:
        ln = ckpt_basename.lower()
        for family, ckpt in self._families.items():
            if ckpt and ckpt_basename.lower() == str(ckpt).lower():
                return family
        for kw in ("anima", "sdxl", "xl", "flux", "qwen", "wan", "ernie", "klein", "krea", "lumina", "zit", "pid"):
            if kw in ln:
                return kw
        return self._preset

    def _select_str(self, wid: str, fallback: str = "") -> str:
        try:
            v = self.query_one(wid, Select).value
        except Exception:
            return fallback
        if v is Select.NULL or v is Select.BLANK or v is None:
            return fallback
        s = str(v)
        if s in ("Select.NULL", "Select.BLANK") or not s:
            return fallback
        return s

    def _basename_to_path(self, module_list: list[dict], basename: str) -> str:
        if not basename:
            return ""
        for m in module_list:
            if os.path.basename(str(m.get("filename", ""))) == basename:
                return str(m.get("filename", ""))
        return ""

    def _build_payload(self) -> dict[str, Any] | None:
        try:
            prompt = self.query_one("#i2i-prompt", TextArea).text.strip()
            neg = self.query_one("#i2i-neg", TextArea).text.strip()
            steps = int(self.query_one("#i2i-steps", Input).value)
            cfg = float(self.query_one("#i2i-cfg", Input).value)
            seed = int(self.query_one("#i2i-seed", Input).value)
            sampler = self._select_str("#i2i-sampler", "DPM++ 2M")
            denoise = float(self.query_one("#i2i-denoise", Input).value)
            ckpt = self._select_str("#i2i-checkpoint")
            vae = self._select_str("#i2i-vae")
        except (ValueError, TypeError) as e:
            self.output_log.write(f"[red]{tr('参数解析错误')}: {e}[/]")
            return None

        w, h = self._input_image.size if self._input_image else (512, 512)

        preset = self._detect_preset(ckpt) if ckpt else self._preset
        additional_modules: list[str] = []
        # 图生图界面仅选择模型 + VAE; Text Encoder 交给预设/后端自动处理
        vae_path = self._basename_to_path(self._vaes, vae)
        if vae_path:
            additional_modules.append(vae_path)

        override_settings: dict[str, Any] = {}
        if ckpt:
            override_settings["sd_model_checkpoint"] = ckpt
            override_settings["forge_preset"] = preset
        if additional_modules:
            override_settings["forge_additional_modules"] = additional_modules

        payload: dict[str, Any] = {
            "init_images": [self._input_b64],
            "prompt": prompt,
            "negative_prompt": neg,
            "steps": steps,
            "cfg_scale": cfg,
            "sampler_name": sampler,
            "denoising_strength": denoise,
            "seed": seed,
            "width": w,
            "height": h,
            "batch_size": 1,
            "n_iter": 1,
            "restore_faces": False,
            "override_settings": override_settings,
            "override_settings_restore_afterwards": True,
        }

        self.output_log.write(f"[dim]{tr('提示词')}: {prompt[:100]}{'...' if len(prompt) > 100 else ''}[/]")
        self.output_log.write(
            f"[dim]{tr('采样器')}={sampler} Steps={steps} CFG={cfg} {tr('种子')}={seed} "
            f"{w}x{h} denoise={denoise}[/]"
        )
        if ckpt:
            self.output_log.write(f"[dim]{tr('模型')}: {ckpt}  VAE: {vae or '自动'}  {tr('预设')}={preset}[/]")
        return payload

    async def _poll_progress(self, client: httpx.AsyncClient) -> None:
        while True:
            try:
                resp = await client.get("/sdapi/v1/progress", timeout=5)
                data = resp.json()
                pct = float(data.get("progress", 0.0) or 0.0) * 100.0
                eta = float(data.get("eta_relative", 0.0) or 0.0)
                state = data.get("state", {}) or {}
                step = state.get("sampling_step", 0)
                total = state.get("sampling_steps", 0)
                self.progress_pct = pct
                if total:
                    if eta > 0:
                        self.info_display.update(trf("进度 {}% | 步骤 {}/{} | 预计剩余 {}s", pct, step, total, eta))
                    else:
                        self.info_display.update(trf("进度 {}% | 步骤 {}/{}", pct, step, total))
                else:
                    self.info_display.update(trf("进度 {}%", pct))
            except Exception:
                pass
            await asyncio.sleep(1.0)

    async def _process_results(self, result: dict[str, Any], payload: dict[str, Any]) -> None:
        info = json.loads(result.get("info", "{}"))
        seed_used = info.get("seed", "unknown")
        model_name = info.get("sd_model_name", "unknown")
        elapsed = info.get("et", 0)

        os.makedirs(OUTPUT_DIR, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        images = result.get("images", [])

        self.output_log.write(f"[bold green]{tr('生成完成')}[/]")
        self.output_log.write(f"  {tr('种子')}: {seed_used}")
        self.output_log.write(f"  {tr('模型')}: {model_name}")

        for i, img_b64 in enumerate(images):
            try:
                image = Image.open(BytesIO(base64.b64decode(img_b64)))
                ext = OUTPUT_FORMAT
                # RGBA 转 RGB 以兼容 JPEG 格式
                if ext in ("jpg", "jpeg"):
                    if image.mode == "RGBA":
                        bg = Image.new("RGB", image.size, (0, 0, 0))
                        bg.paste(image, mask=image.split()[3])
                        image = bg
                    elif image.mode != "RGB":
                        image = image.convert("RGB")
                filename = f"i2i_{timestamp}_seed{seed_used}_{i + 1}.{ext}"
                filepath = os.path.join(OUTPUT_DIR, filename)
                image.save(filepath, format=PIL_FORMAT)
                self.output_log.write(f"  [green]{tr('图片')} {i + 1}: {filepath}[/]")
                if i == 0:
                    self.output_preview.set_image(image)
                    self.info_display.update(trf("{tr('耗时')}:{}s ｜ {tr('种子')}:{}", elapsed, seed_used))

                info_path = filepath.replace(f".{ext}", "_params.json")
                save_params = {
                    "mode": "img2img",
                    "prompt": payload["prompt"],
                    "negative_prompt": payload["negative_prompt"],
                    "steps": payload["steps"],
                    "cfg_scale": payload["cfg_scale"],
                    "sampler": payload.get("sampler_name", ""),
                    "denoising_strength": payload.get("denoising_strength", 0),
                    "seed": seed_used,
                    "width": payload.get("width", 0),
                    "height": payload.get("height", 0),
                    "model": model_name,
                    "timestamp": timestamp,
                    "override_settings": payload.get("override_settings", {}),
                }
                with open(info_path, "w", encoding="utf-8") as f:
                    json.dump(save_params, f, ensure_ascii=False, indent=2)
            except Exception as e:
                self.output_log.write(f"[red]{tr('保存图片失败')} {i + 1}: {e}[/]")

        self.output_log.write(f"[green]{tr('已保存到')}: {os.path.abspath(OUTPUT_DIR)}[/]")
        self._save_last_config()

    # ═══════════════════════════════════════════════════════
    # 记住上次运行参数 (i2i_last_run.json)
    # ═══════════════════════════════════════════════════════

    def _collect_config(self) -> dict:
        def v(wid: str) -> str:
            try:
                return str(self.query_one(wid, Input).value)
            except Exception:
                return ""

        return {
            "prompt": self.query_one("#i2i-prompt", TextArea).text,
            "negative_prompt": self.query_one("#i2i-neg", TextArea).text,
            "steps": v("#i2i-steps"),
            "cfg_scale": v("#i2i-cfg"),
            "seed": v("#i2i-seed"),
            "sampler": self._select_str("#i2i-sampler"),
            "denoising_strength": v("#i2i-denoise"),
            "checkpoint": self._select_str("#i2i-checkpoint"),
            "vae": self._select_str("#i2i-vae"),
            "saved_at": datetime.now().isoformat(),
        }

    def _save_last_config(self) -> None:
        try:
            cfg = self._collect_config()
            cfg.pop("saved_at", None)
            os.makedirs(CONFIG_DIR, exist_ok=True)
            path = os.path.join(CONFIG_DIR, I2I_LAST_CONFIG)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _restore_last_config(self) -> bool:
        path = os.path.join(CONFIG_DIR, I2I_LAST_CONFIG)
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
            if not isinstance(cfg, dict):
                return False
        except Exception:
            return False

        def set_input(wid: str, key: str) -> None:
            try:
                if key in cfg and cfg[key] is not None:
                    self.query_one(wid, Input).value = str(cfg[key])
            except Exception:
                pass

        def set_select(wid: str, key: str) -> None:
            try:
                val = cfg.get(key)
                if not val:
                    return
                sel = self.query_one(wid, Select)
                target = str(val)
                for _, opt in sel._options:
                    if str(opt).lower() == target.lower():
                        sel.value = opt
                        return
            except Exception:
                pass

        try:
            self.query_one("#i2i-prompt", TextArea).text = str(cfg.get("prompt", ""))
            self.query_one("#i2i-neg", TextArea).text = str(cfg.get("negative_prompt", ""))
        except Exception:
            pass
        set_input("#i2i-steps", "steps")
        set_input("#i2i-cfg", "cfg_scale")
        set_input("#i2i-seed", "seed")
        set_select("#i2i-sampler", "sampler")
        set_select("#i2i-checkpoint", "checkpoint")
        set_select("#i2i-vae", "vae")
        set_input("#i2i-denoise", "denoising_strength")
        self._update_denoise_bar()
        self.output_log.write(f"[green]{tr('已恢复上次运行参数')}: {path}[/]")
        return True


# ════════════════════════════════════════════════════════════
# 独立运行入口 (python i2i.py)
# ════════════════════════════════════════════════════════════


class I2IApp(_ClipboardMixin, App[None]):
    """独立运行的图生图应用."""

    TITLE = "SD WebUI 图生图 - ForgeUI Neo"
    SUB_TITLE = "Image-to-Image"

    BINDINGS = [
        Binding("ctrl+q", "quit", "退出", priority=True),
        Binding("ctrl+p", "command_palette", "命令面板"),
    ]

    CSS = APP_CSS + I2I_CSS

    def get_css_variables(self) -> dict[str, str]:
        variables = super().get_css_variables()
        variables.update(compute_css_variables())
        return variables

    def on_mount(self) -> None:
        _apply_terminal_font()
        cfg = get_style_config()
        if cfg["splash"].get("enabled", True) and cfg["logo"].get("enabled", True):
            try:
                self.call_after_refresh(
                    lambda: self.push_screen(SplashScreen(float(cfg["splash"].get("seconds", 2.5))))
                )
            except Exception:
                pass

    def compose(self) -> ComposeResult:
        cfg = get_style_config()
        if cfg["background_image"].get("path"):
            yield BackgroundImage(id="bg-image")
        yield Header(show_clock=True)
        yield I2IPane(id="i2i-pane")
        yield Footer()


def main() -> None:
    I2IApp(driver_class=_pick_driver_class()).run()


if __name__ == "__main__":
    main()
