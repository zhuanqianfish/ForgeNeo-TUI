#!/usr/bin/env python
"""
ForgeUI Neo TUI — 图生图模块 (Image-to-Image)
============================================
被主程序 TUI.py 作为 Tab 嵌入, 也可独立运行 (python i2i.py).

共享基础设施 (国际化 / API 客户端 / 图片预览 / 剪贴板等) 位于 TUI.py。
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
from textual.containers import Grid, Horizontal, ScrollableContainer, Vertical, VerticalScroll
from textual.reactive import reactive
from textual.widgets import (
    Button,
    Checkbox,
    Collapsible,
    Footer,
    Header,
    Input,
    Label,
    ProgressBar,
    RichLog,
    Rule,
    Select,
    SelectionList,
    Static,
    TextArea,
)

from TUI import (
    AD_DEFAULTS,
    AD_FACE_DEFAULT,
    AD_HAND_DEFAULT,
    APP_CSS,
    API_BASE,
    CONFIG_DIR,
    DEFAULT_NEG_PROMPT,
    DEFAULT_PROMPT,
    FALLBACK_SAMPLERS,
    FALLBACK_SCHEDULERS,
    I2I_LAST_CONFIG,
    BackgroundImage,
    ImagePreview,
    NF,
    OUTPUT_DIR,
    OUTPUT_FORMAT,
    PIL_FORMAT,
    RESOLUTIONS,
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
# 图生图面板 CSS (作用域限定在 #i2i-pane 内, 与文生图共存不冲突)
# ════════════════════════════════════════════════════════════


def _denoise_bar(value: float) -> str:
    """渲染 0~1 的装饰条: ○───●────○ (● 为当前位置)"""
    n = 26
    value = max(0.0, min(1.0, value))
    pos = int(round(value * (n - 1)))
    left = "\u2500" * pos
    right = "\u2500" * (n - 1 - pos)
    return f"\u25cb{left}\u25cf{right}\u25cb"


# 图生图模式选项
I2I_MODES: list[tuple[str, str]] = [
    ("img2img", "img2img"),
    ("sketch", "sketch"),
    ("inpaint", "inpaint"),
    ("paint sketch", "paint sketch"),
]

# 缩放模式选项
RESIZE_MODES: list[tuple[str, str]] = [
    ("Resize to (缩放到)", "Resize to"),
    ("Resize by (按比例)", "Resize by"),
]


I2I_CSS = """
#i2i-pane {
    height: 1fr;
    width: 100%;
}

#i2i-pane #i2i-main {
    height: 1fr;
}

/* ── 左: 参数面板 ── */
#i2i-pane #i2i-left {
    width: 55%;
    height: 100%;
    border: solid #1e293b;
    padding: 0 1;
    overflow-y: auto;
    overflow-x: hidden;
    scrollbar-size: 1 1;
    scrollbar-color: #22d3ee #0f172a;
}

/* ── 右: 输出面板 ── */
#i2i-pane #i2i-right {
    width: 45%;
    height: 100%;
    border: solid #1e293b;
    padding: 0 1;
}

/* ── 主参数组 (模型 + 提示词 + 生成参数 合并分组) ── */
#i2i-pane #i2i-group {
    border: round $accent 45%;
    background: $panel $alpha;
    padding: 1;
    margin: 1 0 1 0;
    height: auto;
}
#i2i-pane #i2i-group > Horizontal {
    height: auto;
}
#i2i-pane #i2i-prompt {
    height: $prompt_h;
}
#i2i-pane #i2i-neg {
    height: $neg_h;
}

/* ── 提示词区域 (TextArea + 清空按钮) ── */
#i2i-pane .prompt-area {
    height: auto;
    margin-bottom: 1;
}
#i2i-pane .prompt-area TextArea {
    width: 100%;
}
#i2i-pane .clear-btn {
    dock: right;
    width: auto;
    height: 3;
    min-width: 8;
    padding: 0 1;
    margin: 0;
    background: #1e293b 80%;
    color: #94a3b8;
    border: round #334155 50%;
    text-align: center;
    content-align: center middle;
}
#i2i-pane .clear-btn:hover {
    background: #ef4444 60%;
    color: #fff;
    border: round #ef4444;
}

/* ── 可折叠分区 (LoRA / ADetailer) ── */
#i2i-pane Collapsible {
    margin: 0 0 1 0;
    border: round #334155;
    background: $panel $alpha;
}
#i2i-pane CollapsibleTitle {
    color: #e2e8f0;
    text-style: bold;
    padding: 0 1;
    background: #1e293b;
}
#i2i-pane CollapsibleTitle:hover {
    background: #2b3b52;
}
#i2i-pane CollapsibleTitle:focus {
    background: #22d3ee 35%;
}
#i2i-pane #i2i-sect-lora > CollapsibleTitle { color: #34d399; }
#i2i-pane #i2i-sect-adetailer > CollapsibleTitle { color: #fb923c; }
#i2i-pane #i2i-sect-neveroom > CollapsibleTitle { color: #a78bfa; }
#i2i-pane #i2i-sect-lora { border: round #34d399 45%; }
#i2i-pane #i2i-sect-adetailer { border: round #fb923c 45%; }
#i2i-pane #i2i-sect-neveroom { border: round #a78bfa 45%; }

/* ── 模型选择: 三列一行 ── */
#i2i-pane .model-row {
    height: auto;
    margin-bottom: 1;
}
#i2i-pane .model-cell {
    width: 1fr;
    height: auto;
}
#i2i-pane .model-cell .param-label {
    margin-top: 0;
}
#i2i-pane .model-cell Select,
#i2i-pane .model-cell Input {
    width: 100%;
}
#i2i-pane .model-cell-narrow {
    width: 16%;
}
#i2i-pane .model-cell-narrow Input {
    width: 100%;
}
#i2i-pane #i2i-modules-list {
    height: auto;
    max-height: 8;
    border: solid #334155;
    background: #0d1526;
    padding: 0 1;
}
#i2i-pane #i2i-modules-list:focus {
    border: solid $accent;
}

/* ── 参数网格 ── */
#i2i-pane .param-grid {
    grid-size: 2;
    grid-gutter: 1 1;
    height: auto;
}
#i2i-pane .param-cell {
    height: auto;
}
#i2i-pane .param-cell Input,
#i2i-pane .param-cell Select {
    width: 100%;
}

/* ── 配置行 / LoRA 行 / HR 行 ── */
#i2i-pane .config-row {
    height: auto;
    margin-bottom: 1;
}
#i2i-pane .config-row Input {
    width: 1fr;
}
#i2i-pane .config-row Button {
    width: 16;
    margin-left: 1;
}
#i2i-pane .lora-row {
    height: 3;
    margin-bottom: 0;
}
#i2i-pane .lora-row Checkbox {
    width: 62%;
    padding: 0 1;
}
#i2i-pane .lora-row Input {
    width: 30%;
}
/* ── LoRA 树形目录 ── */
#i2i-pane #i2i-lora-container {
    max-height: 24;
    overflow-y: auto;
    overflow-x: hidden;
    scrollbar-size: 1 1;
    scrollbar-color: #34d399 #0f172a;
}
#i2i-pane .lora-folder {
    margin: 0;
    padding: 0 0 0 1;
    border: round #334155 60%;
}
#i2i-pane .lora-folder > CollapsibleTitle {
    color: #34d399;
    background: #1e293b 80%;
    text-style: bold;
    padding: 0 1;
}
#i2i-pane .lora-folder > CollapsibleTitle:hover {
    background: #2b3b52;
}
#i2i-pane .lora-folder .lora-folder {
    border: round #334155 40%;
}
#i2i-pane .lora-folder .lora-folder > CollapsibleTitle {
    color: #60a5fa;
    text-style: italic;
}
#i2i-pane .lora-leaf {
    height: 3;
    margin-bottom: 0;
    padding-left: 1;
}
#i2i-pane .lora-leaf Checkbox {
    width: 60%;
    padding: 0 1;
}
#i2i-pane .lora-leaf Input {
    width: 30%;
}
#i2i-pane #i2i-lora-summary {
    height: auto;
    min-height: 1;
    color: #64748b;
    text-style: italic;
    padding: 0 1;
    margin: 0 0 1 0;
    background: #0d1526 60%;
    border: round #334155;
}

/* ── 图生图特有: 输入图/蒙版/重绘 ── */
#i2i-pane #i2i-img-section {
    border: round #f472b6 45%;
    background: $panel $alpha;
    padding: 1;
    margin: 1 0 1 0;
    height: auto;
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
#i2i-pane .i2i-btn-row {
    height: auto;
    margin-top: 1;
    margin-bottom: 1;
}
#i2i-pane .i2i-btn-row Button {
    width: 1fr;
    margin: 0 1;
}
#i2i-pane #i2i-denoise {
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
#i2i-pane .i2i-mode-row {
    height: auto;
    margin-bottom: 1;
}
#i2i-pane .i2i-mode-row Select {
    width: 1fr;
}

/* ── 右侧面板 ── */
#i2i-pane #i2i-generate {
    width: 100%;
    height: 3;
    background: #10b981;
    color: #052e22;
    text-style: bold;
    border: round #34d399;
    margin-top: 1;
}
#i2i-pane #i2i-generate:hover {
    background: #34d399;
}
#i2i-pane #i2i-generate:disabled {
    background: #1e293b;
    color: #64748b;
    border: round #334155;
}
#i2i-pane #i2i-status {
    height: 1;
    color: #94a3b8;
    margin-top: 1;
}
#i2i-pane #i2i-progress {
    width: 100%;
    margin: 1 0 0 0;
}
#i2i-pane #i2i-eta {
    height: 1;
    color: #94a3b8;
    text-style: italic;
}
#i2i-pane #i2i-output-preview {
    height: $i2i_preview_h;
    margin-top: 1;
}
#i2i-pane #i2i-log {
    height: 1fr;
    border: solid #1e293b;
    background: #0d1526;
    margin-top: 1;
    padding: 0 1;
}

/* ── 底部按钮栏 ── */
#i2i-pane #i2i-button-bar {
    dock: bottom;
    height: 4;
    align: center middle;
    background: #131c2e;
    border-top: solid #1e293b;
}
#i2i-pane #i2i-button-bar > Button {
    margin: 0 1;
    min-width: 20;
    text-style: bold;
    text-align: center;
    content-align: center middle;
}
#i2i-pane #i2i-refresh {
    background: #f59e0b;
    color: #3b2000;
}
#i2i-pane #i2i-refresh:hover {
    background: #fbbf24;
}
#i2i-pane #i2i-quit {
    background: #ef4444;
    color: #3b0a0a;
}
#i2i-pane #i2i-quit:hover {
    background: #f87171;
}
"""


# ════════════════════════════════════════════════════════════
# 图生图面板
# ════════════════════════════════════════════════════════════


class I2IPane(Vertical):
    """图生图 (img2img) 面板: 左侧参数 + 右侧输出预览/日志."""

    BINDINGS = [
        Binding("ctrl+g", "generate", "生成"),
        Binding("ctrl+r", "refresh", "刷新"),
    ]

    # ── 响应式状态 ──
    generating = reactive(False)
    progress_pct = reactive(0.0)

    # ── API 数据 ──
    _checkpoints: list[dict[str, Any]] = []
    _text_encoders: list[dict[str, Any]] = []
    _vaes: list[dict[str, Any]] = []
    _loras: list[dict[str, Any]] = []
    _samplers: list[str] = list(FALLBACK_SAMPLERS)
    _schedulers: list[str] = list(FALLBACK_SCHEDULERS)
    _ad_models: list[str] = []
    _families: dict[str, str] = {}
    _preset: str = "sd"
    _defaults: dict[str, Any] = {}
    _poll_task: asyncio.Task | None = None
    _gen_task: asyncio.Task | None = None
    _lora_names: dict[str, str] = {}

    # ── 输入图状态 ──
    _input_image: Image.Image | None = None
    _input_b64: str = ""

    # ── 组件引用 ──
    output_log: RichLog
    progress_bar: ProgressBar
    eta_display: Static
    status_display: Static
    lora_container: Vertical
    lora_info: Static
    gen_btn: Button
    refresh_btn: Button

    def compose(self) -> ComposeResult:
        with Horizontal(id="i2i-main"):
            # ────── 左: 参数面板 ──────
            with ScrollableContainer(id="i2i-left"):
                # 主参数组: 模型选择 + 提示词 + 生成参数
                with Vertical(id="i2i-group"):
                    yield Label(tr("模型选择 (Checkpoint / 附加模块)"), classes="sec-label")
                    with Horizontal(classes="model-row"):
                        with Vertical(classes="model-cell"):
                            yield Label(tr("主模型"), classes="param-label")
                            yield Select([("", tr("加载中..."))], id="i2i-checkpoint", allow_blank=False)
                        with Vertical(classes="model-cell"):
                            yield Label(tr("附加模块 (TE/VAE, 可多选)"), classes="param-label")
                            yield SelectionList[str](id="i2i-modules-list")
                        with Vertical(classes="model-cell model-cell-narrow"):
                            yield Label(tr("CLIP skip"), classes="param-label")
                            yield Input("2", id="i2i-clip-skip", type="integer")

                    yield Label(tr("正向提示词 (Prompt)"), classes="sec-label")
                    with Vertical(classes="prompt-area"):
                        yield TextArea(DEFAULT_PROMPT, id="i2i-prompt")
                        yield Button(f"{NF.TRASH} {tr('清空')}", id="i2i-clear-prompt", classes="clear-btn")

                    yield Label(tr("负面提示词 (Negative Prompt)"), classes="sec-label")
                    with Vertical(classes="prompt-area"):
                        yield TextArea(DEFAULT_NEG_PROMPT, id="i2i-neg")
                        yield Button(f"{NF.TRASH} {tr('清空')}", id="i2i-clear-neg", classes="clear-btn")

                    yield Label(tr("生成参数"), classes="sec-label")
                    with Horizontal():
                        yield Select([(s, s) for s in self._samplers], prompt=tr("采样器 (Sampler)"), id="i2i-sampler", value="DPM++ 2M", allow_blank=False)
                        yield Select([(s, s) for s in self._schedulers], prompt=tr("Schedule Type (调度器)"), id="i2i-scheduler", value="beta", allow_blank=False)
                    with Grid(classes="param-grid"):
                        yield from self._param_cell(tr("步数 (Steps)"), "28", "i2i-steps", "integer")
                        yield from self._param_cell(tr("CFG 引导"), "7.0", "i2i-cfg", "number")
                        yield from self._param_cell(tr("蒸馏 CFG (Anima)"), "3.0", "i2i-dcfg", "number")
                        yield from self._param_cell(tr("Shift (sigma)"), "1.0", "i2i-sigma-shift", "number")
                        yield from self._param_cell(tr("种子 (Seed)"), "-1", "i2i-seed", "integer")
                        yield from self._param_cell(tr("分辨率预设"), "", "i2i-resolution", "resolution")
                        yield from self._param_cell(tr("Batch Count"), "1", "i2i-n-iter", "integer")
                        yield from self._param_cell(tr("Batch Size"), "1", "i2i-batch-size", "integer")
                        yield from self._param_cell(tr("宽度 (Width)"), "1024", "i2i-width", "integer")
                        yield from self._param_cell(tr("高度 (Height)"), "1024", "i2i-height", "integer")

                # ── 图生图特有: 输入图 / 蒙版 / 重绘 ──
                with Vertical(id="i2i-img-section"):
                    yield Label(tr("输入图像与蒙版"), classes="sec-label")
                    with Horizontal(classes="i2i-btn-row"):
                        yield Button(f"{NF.IMAGE} {tr('选择图片')}", id="i2i-pick")
                        yield Button(f"{NF.TRASH} {tr('清空')}", id="i2i-clear")
                        yield Button(f"{NF.REFRESH} {tr('随机种子')}", id="i2i-random")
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
                    with Horizontal(classes="i2i-mode-row"):
                        yield Select(I2I_MODES, prompt=tr("图生图模式"), id="i2i-mode", value="img2img", allow_blank=False)
                        yield Select(RESIZE_MODES, prompt=tr("缩放模式"), id="i2i-resize-mode", value="Resize to", allow_blank=False)
                    yield Label(tr("重绘幅度 (Denoising Strength)"), classes="sec-label")
                    with Horizontal(classes="i2i-denoise-row"):
                        yield Input("0.60", id="i2i-denoise", type="number")
                        yield Static(_denoise_bar(0.60), id="i2i-denoise-bar")

                # ── LoRA 选择 ──
                with Collapsible(title=tr("LoRA"), collapsed=False, id="i2i-sect-lora"):
                    with Vertical(classes="contents-pad"):
                        yield Static(tr("正在加载 LoRA 列表..."), id="i2i-lora-info")
                        with Vertical(id="i2i-lora-container"):
                            pass
                yield Static("", id="i2i-lora-summary")

                # ── Never OOM Integrated 插件 ──
                with Collapsible(title=tr("Never OOM Integrated"), collapsed=True, id="i2i-sect-neveroom"):
                    with Vertical(classes="contents-pad"):
                        yield Checkbox(tr("Enabled for UNet (always offload)"), id="i2i-neveroom-unet")
                        yield Checkbox(tr("Enabled for VAE (always tiled)"), id="i2i-neveroom-vae")

                # ── ADetailer 插件 ──
                with Collapsible(title=tr("ADetailer 局部修复 (插件)"), collapsed=False, id="i2i-sect-adetailer"):
                    with Vertical(classes="contents-pad"):
                        with Horizontal(classes="hr-row"):
                            yield Checkbox(tr("自动修脸"), id="i2i-ad-face-enable")
                            yield Select([("", tr("不使用 / 默认"))], prompt=tr("修脸模型"), id="i2i-ad-face-model", allow_blank=False)
                        with Horizontal(classes="hr-row"):
                            yield Checkbox(tr("自动修手"), id="i2i-ad-hand-enable")
                            yield Select([("", tr("不使用 / 默认"))], prompt=tr("修手模型"), id="i2i-ad-hand-model", allow_blank=False)

            # ────── 右: 输出面板 ──────
            with Vertical(id="i2i-right"):
                yield Button(f"{NF.BOLT} {tr('生成图片  (Ctrl+G)')}", id="i2i-generate")
                yield Static(tr("等待连接..."), id="i2i-status")

                yield Label(tr("配置预设"), classes="panel-title")
                yield Select([], prompt=tr("选择配置..."), id="i2i-config-select", allow_blank=True)
                with Horizontal(classes="config-row"):
                    yield Input("", placeholder=tr("新配置名 (留空=覆盖当前)"), id="i2i-config-name")
                    yield Button(tr("保存"), id="i2i-save-config")

                yield Rule()
                yield Label(tr("生成进度"), classes="panel-title")
                yield ProgressBar(id="i2i-progress", total=100, show_eta=False)
                yield Static("", id="i2i-eta")

                yield Label(tr("输出预览"), classes="panel-title")
                yield ImagePreview(tr("无预览"), id="i2i-output-preview", max_w=56, max_h=42)

                yield Label(tr("输出日志"), classes="panel-title")
                yield RichLog(id="i2i-log", highlight=True, markup=True, wrap=True)

        # ────── 底部按钮栏 ──────
        with Horizontal(id="i2i-button-bar"):
            yield Button(f"{NF.REFRESH} {tr('刷新模型 (Ctrl+R)')}", id="i2i-refresh")
            yield Button(f"{NF.QUIT} {tr('退出 (Ctrl+Q)')}", id="i2i-quit", variant="error")

    def _param_cell(self, label: str, value: str, wid: str, ptype: str):
        with Vertical(classes="param-cell"):
            yield Label(label, classes="param-label")
            if ptype == "resolution":
                yield Select([(n, v) for n, v in RESOLUTIONS], id=wid, value=(1024, 1024))
            else:
                yield Input(value, id=wid, type=ptype)

    # ═══════════════════════════════════════════════════════
    # 生命周期
    # ═══════════════════════════════════════════════════════

    async def on_mount(self) -> None:
        self.output_log = self.query_one("#i2i-log", RichLog)
        self.progress_bar = self.query_one("#i2i-progress", ProgressBar)
        self.eta_display = self.query_one("#i2i-eta", Static)
        self.status_display = self.query_one("#i2i-status", Static)
        self.lora_container = self.query_one("#i2i-lora-container", Vertical)
        self.lora_info = self.query_one("#i2i-lora-info", Static)
        self.gen_btn = self.query_one("#i2i-generate", Button)
        self.refresh_btn = self.query_one("#i2i-refresh", Button)

        self.output_log.write("[bold cyan]ForgeUI Neo 图生图 TUI 已启动[/]")
        self.output_log.write(f"  API: {API_BASE}")
        self.output_log.write(f"  {tr('输出目录')}: {os.path.abspath(OUTPUT_DIR)}")
        self.output_log.write("[dim]Ctrl+G 生成 | Ctrl+R 刷新 | Ctrl+Q 退出[/]")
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
        self.gen_btn.disabled = value
        self.gen_btn.label = tr("生成中...") if value else tr("生成图片  (Ctrl+G)")
        self.refresh_btn.disabled = value

    def watch_progress_pct(self, value: float) -> None:
        self.progress_bar.progress = value

    # ═══════════════════════════════════════════════════════
    # API 数据加载
    # ═══════════════════════════════════════════════════════

    @work(exclusive=True, group="api")
    async def load_api_data(self) -> None:
        try:
            self.output_log.write(f"[dim]{tr('正在加载模型数据...')}[/]")
            self.lora_info.update(tr("正在加载 LoRA 列表..."))
            self.status_display.update(tr("正在连接 API..."))
            async with SDClient(SD_WEBUI_URL, timeout=20) as client:
                http = client.http
                for ep in ("/sdapi/v1/refresh-checkpoints", "/sdapi/v1/refresh-loras"):
                    try:
                        await http.post(ep)
                    except Exception:
                        pass

                opts, models, modules, loras, samplers, schedulers, ad = await asyncio.gather(
                    client.get_json("/sdapi/v1/options", {}),
                    client.get_json("/sdapi/v1/sd-models", []),
                    client.get_json("/sdapi/v1/sd-modules", []),
                    client.get_json("/sdapi/v1/loras", []),
                    client.get_json("/sdapi/v1/samplers", []),
                    client.get_json("/sdapi/v1/schedulers", []),
                    client.get_json("/adetailer/v1/ad_model", []),
                )
                # 尝试获取 ADetailer 模型列表 (兼容不同 API 路径)
                if not ad:
                    try:
                        ad = await client.get_json("/adetailer/v1/models", [])
                    except Exception:
                        pass

            self._checkpoints = models or []
            self._loras = loras or []
            self._defaults = opts or {}
            if samplers:
                self._samplers = [s.get("name") for s in samplers if s.get("name")]
            if schedulers:
                self._schedulers = [s.get("name") for s in schedulers if s.get("name")]
            if ad:
                self._ad_models = [str(a) for a in ad if a]
            self._text_encoders, self._vaes = self._split_modules(modules)
            self._families = {
                k.replace("forge_checkpoint_", ""): v
                for k, v in (opts or {}).items()
                if k.startswith("forge_checkpoint_") and v
            }
            self._preset = str((opts or {}).get("forge_preset", "sd") or "sd")

            self._populate_selects(opts or {})
            await self._populate_adetailer_selects()
            await self._populate_loras(self._loras)
            self._apply_model_defaults()

            n_ckpt = len(self._checkpoints)
            n_te = len(self._text_encoders)
            n_vae = len(self._vaes)
            n_lora = len(self._loras)
            self.status_display.update(
                trf("已连接 | {} 模型 | {} 编码器 | {} VAE | {} LoRA", n_ckpt, n_te, n_vae, n_lora)
            )
            self.output_log.write(
                f"[green]OK[/] {trf('加载完成: {} 模型, {} 编码器, {} VAE, {} LoRA, {} 采样器, {} ADetailer 模型', n_ckpt, n_te, n_vae, n_lora, len(self._samplers), len(self._ad_models))}"
            )
            if not self._restore_last_config():
                pass
            self.output_log.write("---")
            self.output_log.write(f"[dim]{tr('参数已就绪, 点击「生成图片」或按 Ctrl+G')}[/]")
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

        # 填充附加模块多选列表 (Text Encoder + VAE 合并)
        modules_list = self.query_one("#i2i-modules-list", SelectionList)
        module_options: list[tuple[str, str, bool]] = []
        current_modules = opts.get("forge_additional_modules", [])
        if not isinstance(current_modules, list):
            current_modules = []
        current_basenames = {os.path.basename(str(p)) for p in current_modules}
        # 如果没有已启用的 VAE，则默认选中 Auto
        has_vae_selected = any(
            os.path.basename(str(m.get("filename", ""))) in current_basenames
            for m in self._vaes
        )

        # VAE Auto 选项固定在顶部 (选中表示不指定 VAE, 使用模型自带)
        module_options.append((f"VAE: {tr('自动 / 无')}", "__vae_auto__", not has_vae_selected))

        for m in self._text_encoders:
            basename = os.path.basename(str(m.get("filename", "")))
            display = f"TE: {m.get('model_name', '?')} ({basename})"
            module_options.append((display, basename, basename in current_basenames))
        for m in self._vaes:
            basename = os.path.basename(str(m.get("filename", "")))
            display = f"VAE: {m.get('model_name', '?')} ({basename})"
            module_options.append((display, basename, basename in current_basenames))

        modules_list.clear_options()
        if len(module_options) > 1:
            modules_list.add_options(module_options)
        else:
            modules_list.add_options([(tr("无可用附加模块"), "", False)])

        self.query_one("#i2i-sampler", Select).set_options([(s, s) for s in self._samplers])
        self.query_one("#i2i-scheduler", Select).set_options([(s, s) for s in self._schedulers])

    def _apply_model_defaults(self) -> None:
        try:
            ckpt = self._select_str("#i2i-checkpoint")
            if ckpt:
                preset = self._detect_preset(ckpt)
                if preset:
                    self._preset = preset
        except Exception:
            pass

    async def _populate_adetailer_selects(self) -> None:
        try:
            face_sel = self.query_one("#i2i-ad-face-model", Select)
            hand_sel = self.query_one("#i2i-ad-hand-model", Select)
        except Exception:
            return
        models = self._ad_models
        face_opts = [("", tr("不使用 / 默认"))] + [(m, m) for m in models]
        hand_opts = [("", tr("不使用 / 默认"))] + [(m, m) for m in models]
        face_sel.set_options(face_opts)
        hand_sel.set_options(hand_opts)
        try:
            face_sel.value = AD_FACE_DEFAULT if AD_FACE_DEFAULT in models else (
                models[0] if models else ""
            )
        except Exception:
            face_sel.value = ""
        face_sel.prompt = tr("修脸模型")
        try:
            hand_sel.value = AD_HAND_DEFAULT if AD_HAND_DEFAULT in models else (
                models[0] if models else ""
            )
        except Exception:
            hand_sel.value = ""
        hand_sel.prompt = tr("修手模型")

    async def _populate_loras(self, lora_list: list[dict[str, Any]]) -> None:
        await self.lora_container.remove_children()
        if not lora_list:
            self.lora_info.update(tr("未获取到 LoRA, 或 API 不支持"))
            self._update_lora_summary()
            return
        self.lora_info.update(trf("共 {} 个 LoRA, 勾选启用并设置权重", len(lora_list)))

        # ── 保存 id→完整名 映射 ──
        self._lora_names = {}
        for i, lora in enumerate(lora_list):
            name = lora.get("name", "")
            if name:
                self._lora_names[str(i)] = name

        # ── 按目录路径构建树形结构 ──
        tree: dict[str, Any] = {}
        root_loras: list[tuple[int, str]] = []

        for i, lora in enumerate(lora_list):
            name = lora.get("name", "")
            if not name:
                continue
            clean_name = name.replace("\\", "/")
            if "/" in clean_name:
                parts = clean_name.split("/")
                folder_path = parts[:-1]
                lora_display = parts[-1]
                current = tree
                for part in folder_path:
                    if part not in current:
                        current[part] = {}
                    current = current[part]
                if "_loras" not in current:
                    current["_loras"] = []
                current["_loras"].append((i, name, lora_display))
            else:
                root_loras.append((i, name))

        async def _build_folder_content(container: Vertical, subtree: dict, depth: int) -> None:
            for folder_name in sorted(k for k in subtree if k != "_loras"):
                sub = subtree[folder_name]
                col = Collapsible(
                    title=f"{NF.FOLDER} {folder_name}",
                    collapsed=(depth >= 1),
                    classes="lora-folder",
                )
                await container.mount(col)
                inner = Vertical()
                await col.mount(inner)
                await _build_folder_content(inner, sub, depth + 1)

            for idx, full_name, display_name in subtree.get("_loras", []):
                row = Horizontal(classes="lora-leaf")
                cb = Checkbox(display_name, id=f"i2i-lora-cb-{idx}")
                wt = Input("1.0", placeholder="权重", id=f"i2i-lora-wt-{idx}", type="number")
                await container.mount(row)
                await row.mount(cb, wt)

        for folder_name in sorted(k for k in tree if k != "_loras"):
            sub = tree[folder_name]
            col = Collapsible(
                title=f"{NF.FOLDER} {folder_name}",
                collapsed=False,
                classes="lora-folder",
            )
            await self.lora_container.mount(col)
            inner = Vertical()
            await col.mount(inner)
            await _build_folder_content(inner, sub, 1)

        for idx, name in root_loras:
            row = Horizontal(classes="lora-row")
            cb = Checkbox(name, id=f"i2i-lora-cb-{idx}")
            wt = Input("1.0", placeholder="权重", id=f"i2i-lora-wt-{idx}", type="number")
            await self.lora_container.mount(row)
            await row.mount(cb, wt)

        self._update_lora_summary()

    def _update_lora_summary(self) -> None:
        try:
            summary = self.query_one("#i2i-lora-summary", Static)
        except Exception:
            return
        selected = self._get_selected_loras()
        if not selected:
            summary.styles.display = "none"
            summary.update("")
            return
        summary.styles.display = "block"
        parts = [f"{name}@{weight:g}" for name, weight in selected]
        summary.update(f"{tr('已选 LoRA')}: {', '.join(parts)}")

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        cb = event.checkbox
        if cb.id and cb.id.startswith("i2i-lora-cb-"):
            self._update_lora_summary()

    def on_input_changed(self, event: Input.Changed) -> None:
        inp = event.input
        if inp.id and inp.id.startswith("i2i-lora-wt-"):
            self._update_lora_summary()
        if inp.id == "i2i-denoise":
            self._update_denoise_bar()

    # ═══════════════════════════════════════════════════════
    # 配置预设
    # ═══════════════════════════════════════════════════════

    def _scan_configs(self) -> list[str]:
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            return sorted(f for f in os.listdir(CONFIG_DIR) if f.lower().endswith(".json"))
        except Exception:
            return []

    def _refresh_config_select(self, select: str | None = None) -> None:
        try:
            sel = self.query_one("#i2i-config-select", Select)
            files = self._scan_configs()
            sel.set_options([(f, f) for f in files])
            target = select if (select and select in files) else ""
            sel.value = target
        except Exception:
            pass

    def _load_config_file(self, path: str) -> dict:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _apply_config(self, cfg: dict) -> None:
        if not cfg:
            return

        def set_input(wid: str, key: str) -> None:
            try:
                if key in cfg and cfg[key] is not None:
                    self.query_one(wid, Input).value = str(cfg[key])
            except Exception:
                pass

        def set_select(wid: str, key: str, fallback_first: bool = False) -> None:
            try:
                val = cfg.get(key)
                sel = self.query_one(wid, Select)
                if val:
                    target = str(val)
                    for _, opt in sel._options:
                        if str(opt).lower() == target.lower():
                            sel.value = opt
                            return
                if fallback_first:
                    for _, opt in sel._options:
                        if str(opt):
                            sel.value = opt
                            return
            except Exception:
                pass

        try:
            self.query_one("#i2i-prompt", TextArea).text = str(cfg.get("prompt", ""))
        except Exception:
            pass
        try:
            self.query_one("#i2i-neg", TextArea).text = str(cfg.get("negative_prompt", ""))
        except Exception:
            pass

        for wid, key in (
            ("#i2i-steps", "steps"), ("#i2i-cfg", "cfg_scale"), ("#i2i-dcfg", "dcfg_scale"),
            ("#i2i-sigma-shift", "sigma_shift"), ("#i2i-seed", "seed"), ("#i2i-n-iter", "n_iter"),
            ("#i2i-batch-size", "batch_size"), ("#i2i-width", "width"), ("#i2i-height", "height"),
            ("#i2i-clip-skip", "clip_skip"), ("#i2i-denoise", "denoising_strength"),
        ):
            set_input(wid, key)
        set_select("#i2i-sampler", "sampler", fallback_first=True)
        set_select("#i2i-scheduler", "scheduler", fallback_first=True)
        set_select("#i2i-checkpoint", "checkpoint", fallback_first=True)
        # 恢复附加模块多选
        try:
            modules_list = self.query_one("#i2i-modules-list", SelectionList)
            saved_modules = cfg.get("additional_modules", [])
            if isinstance(saved_modules, list):
                modules_list.deselect_all()
                for value in saved_modules:
                    try:
                        modules_list.select(value)
                    except Exception:
                        pass
        except Exception:
            pass

        try:
            loras = cfg.get("loras", [])
            for idx_str, full_name in self._lora_names.items():
                cb_id = f"i2i-lora-cb-{idx_str}"
                wt_id = f"i2i-lora-wt-{idx_str}"
                for lora_name, weight in loras:
                    if str(lora_name) == full_name:
                        try:
                            cb = self.lora_container.query_one(f"#{cb_id}", Checkbox)
                            wt = self.lora_container.query_one(f"#{wt_id}", Input)
                            cb.value = True
                            wt.value = str(weight)
                        except Exception:
                            pass
                        break
        except Exception:
            pass
        self._update_lora_summary()

        try:
            ad = cfg.get("adetailer", {}) or {}
            self.query_one("#i2i-ad-face-enable", Checkbox).value = bool(ad.get("face_enabled", False))
            self.query_one("#i2i-ad-hand-enable", Checkbox).value = bool(ad.get("hand_enabled", False))
            set_select("#i2i-ad-face-model", "face_model")
            set_select("#i2i-ad-hand-model", "hand_model")
        except Exception:
            pass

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
        elif btn == "i2i-refresh":
            self.action_refresh()
        elif btn == "i2i-quit":
            self.app.exit()
        elif btn == "i2i-save-config":
            self._save_current_config()
        elif btn == "i2i-clear-prompt":
            try:
                self.query_one("#i2i-prompt", TextArea).text = ""
            except Exception:
                pass
        elif btn == "i2i-clear-neg":
            try:
                self.query_one("#i2i-neg", TextArea).text = ""
            except Exception:
                pass

    def action_generate(self) -> None:
        self._gen_task = asyncio.create_task(self._run_generation())

    def action_refresh(self) -> None:
        self.refresh_btn.disabled = True
        self.load_api_data()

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
        self.input_preview = self.query_one("#i2i-input-preview", ImagePreview)
        self.input_preview.set_image(self._input_image)
        self.mask_preview = self.query_one("#i2i-mask-preview", ImagePreview)
        self.mask_preview.set_image(self._input_image)
        self.query_one("#i2i-wh", Static).update(f"W:{w}  H:{h}")
        self.output_log.write(f"[green]{tr('已载入输入图')}: {path} ({w}x{h})[/]")

    def _clear_input(self) -> None:
        self._input_image = None
        self._input_b64 = ""
        try:
            self.query_one("#i2i-input-preview", ImagePreview).set_image(None)
            self.query_one("#i2i-mask-preview", ImagePreview).set_image(None)
            self.query_one("#i2i-wh", Static).update("")
        except Exception:
            pass
        self.output_log.write(f"[dim]{tr('已清空输入图')}[/]")

    def _pick_image(self) -> None:
        path = pick_image_file()
        if not path:
            self.output_log.write("[yellow]" + tr("未选择文件 (可在无 GUI 环境手动改代码或使用 fspicker)") + "[/]")
            return
        self._set_input_image(path)

    def _update_denoise_bar(self) -> None:
        try:
            v = float(self.query_one("#i2i-denoise", Input).value)
            self.query_one("#i2i-denoise-bar", Static).update(_denoise_bar(v))
        except (ValueError, TypeError):
            pass

    # ═══════════════════════════════════════════════════════
    # 生成图片
    # ═══════════════════════════════════════════════════════

    async def _run_generation(self) -> None:
        if self.generating:
            return
        if not self._input_image:
            self.output_log.write(f"[yellow]{tr('请先选择输入图片')}[/]")
            return
        if not await self._check_api():
            return
        payload = self._build_payload()
        if payload is None:
            return

        self.generating = True
        self.progress_pct = 0.0
        self.progress_bar.progress = 0
        self.eta_display.update(tr("准备中..."))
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

    async def _check_api(self) -> bool:
        try:
            async with SDClient(SD_WEBUI_URL, timeout=5) as client:
                resp = await client.http.get("/sdapi/v1/sd-models", timeout=5)
                return resp.status_code == 200
        except Exception:
            self.output_log.write(f"[red]{tr('无法连接 SD WebUI')} ({SD_WEBUI_URL})[/]")
            self.output_log.write("[yellow]1) WebUI 已启动  2) 已添加 --api 参数[/]")
            return False

    def _detect_preset(self, ckpt_basename: str) -> str:
        ln = ckpt_basename.lower()
        for family, ckpt in self._families.items():
            if ckpt and ckpt_basename.lower() == str(ckpt).lower():
                return family
        for kw in ("anima", "sdxl", "xl", "flux", "qwen", "wan", "ernie", "klein", "krea", "lumina", "zit", "pid"):
            if kw in ln:
                return kw
        return self._preset

    def _basename_to_path(self, module_list: list[dict], basename: str) -> str:
        if not basename:
            return ""
        for m in module_list:
            if os.path.basename(str(m.get("filename", ""))) == basename:
                return str(m.get("filename", ""))
        return ""

    def _get_selected_loras(self) -> list[tuple[str, float]]:
        result: list[tuple[str, float]] = []
        try:
            checkboxes = self.lora_container.query(".lora-leaf Checkbox, .lora-row Checkbox")
        except Exception:
            checkboxes = []
        for cb in checkboxes:
            if not cb.value:
                continue
            if cb.id and cb.id.startswith("i2i-lora-cb-"):
                idx_str = cb.id[len("i2i-lora-cb-"):]
                name = self._lora_names.get(idx_str, str(cb.label))
            else:
                name = str(cb.label)
            try:
                wt_inp = cb.parent.query_one(Input)
                weight = float(wt_inp.value)
            except (ValueError, TypeError, Exception):
                weight = 1.0
            result.append((name, weight))
        return result

    def _ad_arg(self, model: str) -> list[Any]:
        """ADetailer 参数列表 (按 SD WebUI API 要求的顺序)."""
        return [
            model,                          # ad_model
            AD_DEFAULTS["ad_confidence"],    # ad_confidence
            AD_DEFAULTS["ad_steps"],         # ad_steps
            AD_DEFAULTS["ad_cfg_scale"],     # ad_cfg_scale
            AD_DEFAULTS["ad_denoising_strength"],  # ad_denoising_strength
            AD_DEFAULTS["ad_inpaint_only_masked"], # ad_inpaint_only_masked
            AD_DEFAULTS["ad_inpaint_only_masked_padding"],  # ad_inpaint_only_masked_padding
        ]

    def _build_payload(self) -> dict[str, Any] | None:
        try:
            prompt = self.query_one("#i2i-prompt", TextArea).text.strip()
            neg = self.query_one("#i2i-neg", TextArea).text.strip()
            steps = int(self.query_one("#i2i-steps", Input).value)
            cfg = float(self.query_one("#i2i-cfg", Input).value)
            dcfg = float(self.query_one("#i2i-dcfg", Input).value)
            sigma_shift = float(self.query_one("#i2i-sigma-shift", Input).value)
            seed = int(self.query_one("#i2i-seed", Input).value)
            sampler = self._select_str("#i2i-sampler", "DPM++ 2M")
            scheduler = self._select_str("#i2i-scheduler", "beta")
            n_iter = int(self.query_one("#i2i-n-iter", Input).value)
            batch_size = int(self.query_one("#i2i-batch-size", Input).value)
            width = int(self.query_one("#i2i-width", Input).value)
            height = int(self.query_one("#i2i-height", Input).value)
            denoise = float(self.query_one("#i2i-denoise", Input).value)
            ckpt = self._select_str("#i2i-checkpoint")
            clip_skip = int(self.query_one("#i2i-clip-skip", Input).value)
            selected_loras = self._get_selected_loras()
        except (ValueError, TypeError) as e:
            self.output_log.write(f"[red]{tr('参数解析错误')}: {e}[/]")
            return None

        full_prompt = prompt
        for lora_name, lora_weight in selected_loras:
            full_prompt += f" <lora:{lora_name}:{lora_weight}>"

        preset = self._detect_preset(ckpt) if ckpt else self._preset
        # 从多选列表收集附加模块 (跳过 __vae_auto__ 等特殊标记)
        additional_modules: list[str] = []
        try:
            modules_list = self.query_one("#i2i-modules-list", SelectionList)
            selected_basenames = modules_list.selected
            for basename in selected_basenames:
                if basename.startswith("__"):
                    continue
                path = self._basename_to_path(self._text_encoders + self._vaes, basename)
                if path:
                    additional_modules.append(path)
        except Exception:
            pass

        override_settings: dict[str, Any] = {}
        if ckpt:
            override_settings["sd_model_checkpoint"] = ckpt
            override_settings["forge_preset"] = preset
        if additional_modules:
            override_settings["forge_additional_modules"] = additional_modules
        if clip_skip:
            override_settings["CLIP_stop_at_last_layers"] = clip_skip

        # ADetailer
        ad_args: list[list[Any]] = []
        try:
            face_en = self.query_one("#i2i-ad-face-enable", Checkbox).value
            hand_en = self.query_one("#i2i-ad-hand-enable", Checkbox).value
            if face_en:
                face_model = self._select_str("#i2i-ad-face-model")
                ad_args.append(self._ad_arg(face_model or AD_FACE_DEFAULT))
            if hand_en:
                hand_model = self._select_str("#i2i-ad-hand-model")
                ad_args.append(self._ad_arg(hand_model or AD_HAND_DEFAULT))
        except Exception:
            pass

        # 图生图模式 & 缩放模式
        i2i_mode = self._select_str("#i2i-mode", "img2img")
        resize_mode = self._select_str("#i2i-resize-mode", "Resize to")
        resize_mode_map = {"Resize to": 0, "Resize by": 1}

        payload: dict[str, Any] = {
            "init_images": [self._input_b64],
            "prompt": full_prompt,
            "negative_prompt": neg,
            "steps": steps,
            "cfg_scale": cfg,
            "sampler_name": sampler,
            "scheduler": scheduler,
            "denoising_strength": denoise,
            "seed": seed,
            "width": width,
            "height": height,
            "batch_size": batch_size,
            "n_iter": n_iter,
            "restore_faces": False,
            "resize_mode": resize_mode_map.get(resize_mode, 0),
            "override_settings": override_settings,
            "override_settings_restore_afterwards": True,
        }

        # Forge 特有参数
        if dcfg != 3.0:
            payload["dcfg_scale"] = dcfg
        if sigma_shift != 1.0:
            payload["sigma_shift"] = sigma_shift

        # 设置图生图模式
        if i2i_mode == "sketch":
            payload["mode"] = 1
        elif i2i_mode == "inpaint":
            payload["mode"] = 2
        elif i2i_mode == "paint sketch":
            payload["mode"] = 3
        else:
            payload["mode"] = 0

        # Never OOM Integrated
        neveroom_scripts: dict[str, Any] = {}
        try:
            if self.query_one("#i2i-neveroom-unet", Checkbox).value:
                neveroom_scripts["enabled_unet"] = True
            if self.query_one("#i2i-neveroom-vae", Checkbox).value:
                neveroom_scripts["enabled_vae"] = True
        except Exception:
            pass
        if neveroom_scripts:
            if "alwayson_scripts" not in payload:
                payload["alwayson_scripts"] = {}
            payload["alwayson_scripts"]["Never OOM Integrated"] = neveroom_scripts

        if ad_args:
            if "alwayson_scripts" not in payload:
                payload["alwayson_scripts"] = {}
            payload["alwayson_scripts"]["ADetailer"] = {"args": ad_args}

        self.output_log.write(f"[dim]{tr('提示词')}: {full_prompt[:100]}{'...' if len(full_prompt) > 100 else ''}[/]")
        self.output_log.write(
            f"[dim]Steps={steps} CFG={cfg} DCFG={dcfg} Shift={sigma_shift} "
            f"{tr('采样器')}={sampler} Schedule={scheduler} {tr('预设')}={preset}[/]"
        )
        if ckpt:
            self.output_log.write(f"[dim]{tr('模型')}: {ckpt}[/]")
        self.output_log.write(f"[dim]{tr('图生图模式')}: {i2i_mode}  {tr('缩放模式')}: {resize_mode}[/]")
        if additional_modules:
            self.output_log.write(f"[dim]{tr('附加模块')}: {', '.join(os.path.basename(p) for p in additional_modules)}[/]")
        if selected_loras:
            self.output_log.write(f"[dim]LoRA: {', '.join(f'{n}@{w}' for n, w in selected_loras)}[/]")
        if ad_args:
            self.output_log.write(
                f"[dim]ADetailer: {', '.join(str(a[0]) for a in ad_args)} "
                f"(steps={AD_DEFAULTS['ad_steps']}, cfg={AD_DEFAULTS['ad_cfg_scale']}, "
                f"denoise={AD_DEFAULTS['ad_denoising_strength']})[/]"
            )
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
                        self.eta_display.update(trf("进度 {}% | 步骤 {}/{} | 预计剩余 {}s", pct, step, total, eta))
                    else:
                        self.eta_display.update(trf("进度 {}% | 步骤 {}/{}", pct, step, total))
                else:
                    self.eta_display.update(trf("进度 {}%", pct))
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
        self.output_log.write(f"  {tr('采样器')}: {payload.get('sampler_name', '')}")
        self.output_log.write(f"  {tr('数量')}: {len(images)}")

        try:
            preview = self.query_one("#i2i-output-preview", ImagePreview)
        except Exception:
            preview = None

        for i, img_b64 in enumerate(images):
            try:
                image = Image.open(BytesIO(base64.b64decode(img_b64)))
                ext = OUTPUT_FORMAT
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
                if preview is not None and i == 0:
                    preview.set_image(image)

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
    # 配置预设保存/恢复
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
            "dcfg_scale": v("#i2i-dcfg"),
            "sigma_shift": v("#i2i-sigma-shift"),
            "seed": v("#i2i-seed"),
            "n_iter": v("#i2i-n-iter"),
            "batch_size": v("#i2i-batch-size"),
            "width": v("#i2i-width"),
            "height": v("#i2i-height"),
            "clip_skip": v("#i2i-clip-skip"),
            "sampler": self._select_str("#i2i-sampler"),
            "scheduler": self._select_str("#i2i-scheduler"),
            "checkpoint": self._select_str("#i2i-checkpoint"),
            "additional_modules": list(self.query_one("#i2i-modules-list", SelectionList).selected),
            "denoising_strength": v("#i2i-denoise"),
            "loras": self._get_selected_loras(),
            "adetailer": {
                "face_enabled": self.query_one("#i2i-ad-face-enable", Checkbox).value,
                "hand_enabled": self.query_one("#i2i-ad-hand-enable", Checkbox).value,
                "face_model": self._select_str("#i2i-ad-face-model"),
                "hand_model": self._select_str("#i2i-ad-hand-model"),
            },
            "saved_at": datetime.now().isoformat(),
        }

    def _save_current_config(self) -> None:
        try:
            name_inp = self.query_one("#i2i-config-name", Input)
            name = name_inp.value.strip()
            sel = self.query_one("#i2i-config-select", Select)
            if not name:
                name = str(sel.value) if sel.value and sel.value not in (Select.NULL, Select.BLANK, "") else ""
            if not name:
                name = "i2i_config.json"
            if not name.endswith(".json"):
                name += ".json"
            path = os.path.join(CONFIG_DIR, name)
            cfg = self._collect_config()
            cfg.pop("saved_at", None)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            self._refresh_config_select(select=name)
            self.output_log.write(f"[green]{tr('配置已保存')}: {path}[/]")
        except Exception as e:
            self.output_log.write(f"[red]{tr('保存配置失败')}: {e}[/]")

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

        def set_select(wid: str, key: str, fallback_first: bool = False) -> None:
            try:
                val = cfg.get(key)
                sel = self.query_one(wid, Select)
                if val:
                    target = str(val)
                    for _, opt in sel._options:
                        if str(opt).lower() == target.lower():
                            sel.value = opt
                            return
                if fallback_first:
                    for _, opt in sel._options:
                        if str(opt):
                            sel.value = opt
                            return
            except Exception:
                pass

        try:
            self.query_one("#i2i-prompt", TextArea).text = str(cfg.get("prompt", ""))
            self.query_one("#i2i-neg", TextArea).text = str(cfg.get("negative_prompt", ""))
        except Exception:
            pass

        for wid, key in (
            ("#i2i-steps", "steps"), ("#i2i-cfg", "cfg_scale"), ("#i2i-dcfg", "dcfg_scale"),
            ("#i2i-sigma-shift", "sigma_shift"), ("#i2i-seed", "seed"), ("#i2i-n-iter", "n_iter"),
            ("#i2i-batch-size", "batch_size"), ("#i2i-width", "width"), ("#i2i-height", "height"),
            ("#i2i-clip-skip", "clip_skip"), ("#i2i-denoise", "denoising_strength"),
        ):
            set_input(wid, key)
        set_select("#i2i-sampler", "sampler", fallback_first=True)
        set_select("#i2i-scheduler", "scheduler", fallback_first=True)
        set_select("#i2i-checkpoint", "checkpoint", fallback_first=True)

        try:
            loras = cfg.get("loras", [])
            for idx_str, full_name in self._lora_names.items():
                cb_id = f"i2i-lora-cb-{idx_str}"
                wt_id = f"i2i-lora-wt-{idx_str}"
                for lora_name, weight in loras:
                    if str(lora_name) == full_name:
                        try:
                            cb = self.lora_container.query_one(f"#{cb_id}", Checkbox)
                            wt = self.lora_container.query_one(f"#{wt_id}", Input)
                            cb.value = True
                            wt.value = str(weight)
                        except Exception:
                            pass
                        break
        except Exception:
            pass
        self._update_lora_summary()

        try:
            ad = cfg.get("adetailer", {}) or {}
            self.query_one("#i2i-ad-face-enable", Checkbox).value = bool(ad.get("face_enabled", False))
            self.query_one("#i2i-ad-hand-enable", Checkbox).value = bool(ad.get("hand_enabled", False))
            set_select("#i2i-ad-face-model", "face_model")
            set_select("#i2i-ad-hand-model", "hand_model")
        except Exception:
            pass

        self._update_denoise_bar()
        self.output_log.write(f"[green]{tr('已恢复上次运行参数')}: {path}[/]")
        return True


# ════════════════════════════════════════════════════════════
# 独立运行入口 (python i2i.py)
# ════════════════════════════════════════════════════════════


class I2IApp(App):
    """独立运行的图生图应用."""

    CSS = APP_CSS + I2I_CSS

    BINDINGS = [
        Binding("ctrl+q", "quit", "退出"),
    ]

    def __init__(self, **kw: Any):
        super().__init__(**kw)
        self._driver_class = _pick_driver_class()

    def on_mount(self) -> None:
        _apply_terminal_font()
        cfg = get_style_config()
        bg_path = cfg.get("background_image", {}).get("path", "")
        if bg_path:
            self.mount(BackgroundImage(), before=0)

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="i2i"):
            with TabPane(tr("图生图"), id="i2i"):
                yield I2IPane()
        yield Footer()


def main() -> None:
    app = I2IApp()
    app.run()


if __name__ == "__main__":
    main()
