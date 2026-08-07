#!/usr/bin/env python
"""
ForgeUI Neo TUI — 文生图模块 (Text-to-Image)
============================================
被主程序 TUI.py 作为 Tab 嵌入, 也可独立运行 (python t2i.py).

共享基础设施 (国际化 / API 客户端 / 图片预览 / 剪贴板等) 位于 TUI.py。
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from datetime import datetime
from io import BytesIO
from typing import Any

import httpx
from PIL import Image

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, ScrollableContainer, Vertical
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
    DEFAULT_CONFIG,
    DEFAULT_NEG_PROMPT,
    DEFAULT_PROMPT,
    FALLBACK_SAMPLERS,
    FALLBACK_SCHEDULERS,
    BackgroundImage,
    ImagePreview,
    LAST_CONFIG,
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
    tr,
    trf,
)

# ════════════════════════════════════════════════════════════
# 文生图面板 CSS (作用域限定在 #t2i-pane 内, 与图生图共存不冲突)
# ════════════════════════════════════════════════════════════

T2I_CSS = """
#t2i-pane {
    height: 1fr;
    width: 100%;
}

#t2i-pane #main-layout {
    height: 1fr;
}

/* ── 左: 参数面板 ── */
#t2i-pane #param-panel {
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
#t2i-pane #output-panel {
    width: 45%;
    height: 100%;
    border: solid #1e293b;
    padding: 0 1;
}

/* ── 主参数组 (模型 + 提示词 + 生成参数 合并分组) ── */
#t2i-pane #t2i-group {
    border: round $accent 45%;
    background: $panel $alpha;
    padding: 1;
    margin: 1 0 1 0;
    height: auto;
}
#t2i-pane #t2i-group > Horizontal {
    height: auto;
}
#t2i-pane #prompt {
    height: $prompt_h;
}
#t2i-pane #neg-prompt {
    height: $neg_h;
}
/* ── 提示词区域 (TextArea + 清空按钮) ── */
#t2i-pane .prompt-area {
    height: auto;
    margin-bottom: 1;
}
#t2i-pane .prompt-area TextArea {
    width: 100%;
}
#t2i-pane .clear-btn {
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
#t2i-pane .clear-btn:hover {
    background: #ef4444 60%;
    color: #fff;
    border: round #ef4444;
}

/* ── 可折叠分区 (LoRA / ADetailer) ── */
#t2i-pane Collapsible {
    margin: 0 0 1 0;
    border: round #334155;
    background: $panel $alpha;
}
#t2i-pane CollapsibleTitle {
    color: #e2e8f0;
    text-style: bold;
    padding: 0 1;
    background: #1e293b;
}
#t2i-pane CollapsibleTitle:hover {
    background: #2b3b52;
}
#t2i-pane CollapsibleTitle:focus {
    background: #22d3ee 35%;
}
#t2i-pane #sect-lora > CollapsibleTitle { color: #34d399; }
#t2i-pane #sect-adetailer > CollapsibleTitle { color: #fb923c; }
#t2i-pane #sect-neveroom > CollapsibleTitle { color: #a78bfa; }
#t2i-pane #sect-lora { border: round #34d399 45%; }
#t2i-pane #sect-adetailer { border: round #fb923c 45%; }
#t2i-pane #sect-neveroom { border: round #a78bfa 45%; }

/* ── 模型选择: 三列一行 ── */
#t2i-pane .model-row {
    height: auto;
    margin-bottom: 1;
}
#t2i-pane .model-cell {
    width: 1fr;
    height: auto;
}
#t2i-pane .model-cell .param-label {
    margin-top: 0;
}
#t2i-pane .model-cell Select,
#t2i-pane .model-cell Input {
    width: 100%;
}
#t2i-pane .model-cell-narrow {
    width: 16%;
}
#t2i-pane .model-cell-narrow Input {
    width: 100%;
}
#t2i-pane #modules-list {
    height: auto;
    max-height: 8;
    border: solid #334155;
    background: #0d1526;
    padding: 0 1;
}
#t2i-pane #modules-list:focus {
    border: solid $accent;
}

/* ── 参数网格 ── */
#t2i-pane .param-grid {
    grid-size: 2;
    grid-gutter: 1 1;
    height: auto;
}
#t2i-pane .param-cell {
    height: auto;
}
#t2i-pane .param-cell Input,
#t2i-pane .param-cell Select {
    width: 100%;
}

/* ── 配置行 / LoRA 行 / HR 行 ── */
#t2i-pane .config-row {
    height: auto;
    margin-bottom: 1;
}
#t2i-pane .config-row Input {
    width: 1fr;
}
#t2i-pane .config-row Button {
    width: 16;
    margin-left: 1;
}
#t2i-pane .lora-row {
    height: 3;
    margin-bottom: 0;
}
#t2i-pane .lora-row Checkbox {
    width: 62%;
    padding: 0 1;
}
#t2i-pane .lora-row Input {
    width: 30%;
}
/* ── LoRA 树形目录 ── */
#t2i-pane #lora-container {
    max-height: 24;
    overflow-y: auto;
    overflow-x: hidden;
    scrollbar-size: 1 1;
    scrollbar-color: #34d399 #0f172a;
}
#t2i-pane .lora-folder {
    margin: 0;
    padding: 0 0 0 1;
    border: round #334155 60%;
}
#t2i-pane .lora-folder > CollapsibleTitle {
    color: #34d399;
    background: #1e293b 80%;
    text-style: bold;
    padding: 0 1;
}
#t2i-pane .lora-folder > CollapsibleTitle:hover {
    background: #2b3b52;
}
#t2i-pane .lora-folder .lora-folder {
    border: round #334155 40%;
}
#t2i-pane .lora-folder .lora-folder > CollapsibleTitle {
    color: #60a5fa;
    text-style: italic;
}
#t2i-pane .lora-leaf {
    height: 3;
    margin-bottom: 0;
    padding-left: 1;
}
#t2i-pane .lora-leaf Checkbox {
    width: 60%;
    padding: 0 1;
}
#t2i-pane .lora-leaf Input {
    width: 30%;
}
#t2i-pane #lora-summary {
    height: auto;
    min-height: 1;
    color: #64748b;
    text-style: italic;
    padding: 0 1;
    margin: 0 0 1 0;
    background: #0d1526 60%;
    border: round #334155;
}
#t2i-pane .hr-row {
    height: auto;
    margin-bottom: 1;
}
#t2i-pane .hr-row Checkbox {
    width: 40%;
}
#t2i-pane .hr-row Input,
#t2i-pane .hr-row Select {
    width: 50%;
}

/* ── 右侧面板 ── */
#t2i-pane #generate {
    width: 100%;
    height: 3;
    background: #10b981;
    color: #052e22;
    text-style: bold;
    border: round #34d399;
    margin-top: 1;
}
#t2i-pane #generate:hover {
    background: #34d399;
}
#t2i-pane #generate:disabled {
    background: #1e293b;
    color: #64748b;
    border: round #334155;
}
#t2i-pane #status-display {
    height: 1;
    color: #94a3b8;
    margin-top: 1;
}
#t2i-pane #progress {
    width: 100%;
    margin: 1 0 0 0;
}
#t2i-pane #eta-display {
    height: 1;
    color: #94a3b8;
    text-style: italic;
}
#t2i-pane #t2i-preview {
    height: $preview_h;
    margin-top: 1;
}
#t2i-pane #output-log {
    height: 1fr;
    border: solid #1e293b;
    background: #0d1526;
    margin-top: 1;
    padding: 0 1;
}

/* ── 底部按钮栏 ── */
#t2i-pane #button-bar {
    dock: bottom;
    height: 4;
    align: center middle;
    background: #131c2e;
    border-top: solid #1e293b;
}
#t2i-pane #button-bar > Button {
    margin: 0 1;
    min-width: 20;
    text-style: bold;
    text-align: center;
    content-align: center middle;
}
#t2i-pane #refresh {
    background: #f59e0b;
    color: #3b2000;
}
#t2i-pane #refresh:hover {
    background: #fbbf24;
}
#t2i-pane #save-config-bottom {
    background: #8b5cf6;
    color: #1e0a3c;
}
#t2i-pane #save-config-bottom:hover {
    background: #a78bfa;
}
#t2i-pane #quit {
    background: #ef4444;
    color: #3b0a0a;
}
#t2i-pane #quit:hover {
    background: #f87171;
}
"""


# ════════════════════════════════════════════════════════════
# 文生图面板
# ════════════════════════════════════════════════════════════


class T2IPane(Vertical):
    """文生图 (txt2img) 面板: 左侧参数 + 右侧输出预览/日志."""

    BINDINGS = [
        Binding("ctrl+g", "generate", "生成"),
        Binding("ctrl+r", "refresh", "刷新"),
        Binding("ctrl+s", "save_config", "保存"),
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
    _upscalers: list[str] = ["Latent"]  # 默认兜底
    _families: dict[str, str] = {}
    _preset: str = "sd"
    _defaults: dict[str, Any] = {}
    _poll_task: asyncio.Task | None = None
    _gen_task: asyncio.Task | None = None
    _lora_names: dict[str, str] = {}  # lora-cb-{idx} → 完整 LoRA 名 (含路径)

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
        with Horizontal(id="main-layout"):
            # ────── 左: 参数面板 ──────
            with ScrollableContainer(id="param-panel"):
                # 主参数组: 模型选择 + 提示词 + 生成参数
                with Vertical(id="t2i-group"):
                    yield Label(tr("模型选择 (Checkpoint / 附加模块)"), classes="sec-label")
                    with Horizontal(classes="model-row"):
                        with Vertical(classes="model-cell"):
                            yield Label(tr("主模型"), classes="param-label")
                            yield Select([("", tr("加载中..."))], id="checkpoint", allow_blank=False)
                        with Vertical(classes="model-cell"):
                            yield Label(tr("附加模块 (TE/VAE, 可多选)"), classes="param-label")
                            yield SelectionList[str](id="modules-list")
                        with Vertical(classes="model-cell model-cell-narrow"):
                            yield Label(tr("CLIP skip"), classes="param-label")
                            yield Input("2", id="clip-skip", type="integer")

                    yield Label(tr("正向提示词 (Prompt)"), classes="sec-label")
                    with Vertical(classes="prompt-area"):
                        yield TextArea(DEFAULT_PROMPT, id="prompt")
                        yield Button(f"{NF.TRASH} {tr('清空')}", id="clear-prompt", classes="clear-btn")

                    yield Label(tr("负面提示词 (Negative Prompt)"), classes="sec-label")
                    with Vertical(classes="prompt-area"):
                        yield TextArea(DEFAULT_NEG_PROMPT, id="neg-prompt")
                        yield Button(f"{NF.TRASH} {tr('清空')}", id="clear-neg", classes="clear-btn")

                    yield Label(tr("生成参数"), classes="sec-label")
                    with Horizontal():
                        yield Select([(s, s) for s in self._samplers], prompt=tr("采样器 (Sampler)"), id="sampler", value="ER SDE", allow_blank=False)
                        yield Select([(s, s) for s in self._schedulers], prompt=tr("Schedule Type (调度器)"), id="scheduler", value="beta", allow_blank=False)
                    with Grid(classes="param-grid"):
                        yield from self._param_cell(tr("步数 (Steps)"), "32", "steps", "integer")
                        yield from self._param_cell(tr("CFG 引导"), "4.0", "cfg-scale", "number")
                        yield from self._param_cell(tr("蒸馏 CFG (Anima)"), "3.0", "dcfg-scale", "number")
                        yield from self._param_cell(tr("Shift (sigma)"), "1.0", "sigma-shift", "number")
                        yield from self._param_cell(tr("种子 (Seed)"), "-1", "seed", "integer")
                        yield from self._param_cell(tr("分辨率预设"), "", "resolution", "resolution")
                        yield from self._param_cell(tr("Batch Count"), "1", "n-iter", "integer")
                        yield from self._param_cell(tr("Batch Size"), "1", "batch-size", "integer")
                        yield from self._param_cell(tr("宽度 (Width)"), "1024", "width", "integer")
                        yield from self._param_cell(tr("高度 (Height)"), "1024", "height", "integer")

                    yield Label(tr("高清修复 (HR Fix)"), classes="sec-label")
                    with Horizontal(classes="hr-row"):
                        yield Checkbox(tr("启用高清修复"), id="enable-hr")
                        yield Input("2.0", placeholder=tr("放大倍数"), id="hr-scale", type="number")
                    with Horizontal(classes="hr-row"):
                        yield Select([(s, s) for s in self._upscalers], prompt=tr("放大器"), id="hr-upscaler", value="Latent", allow_blank=False)
                        yield Input("0.7", placeholder=tr("降噪强度"), id="denoising", type="number")

                # ── LoRA 选择 (可折叠, 折叠时也显示已选摘要) ──
                with Collapsible(title=tr("LoRA"), collapsed=False, id="sect-lora"):
                    with Vertical(classes="contents-pad"):
                        yield Static(tr("正在加载 LoRA 列表..."), id="lora-info")
                        with Vertical(id="lora-container"):
                            pass
                yield Static("", id="lora-summary")

                # ── Never OOM Integrated 插件 ──
                with Collapsible(title=tr("Never OOM Integrated"), collapsed=True, id="sect-neveroom"):
                    with Vertical(classes="contents-pad"):
                        yield Checkbox(tr("Enabled for UNet (always offload)"), id="neveroom-unet")
                        yield Checkbox(tr("Enabled for VAE (always tiled)"), id="neveroom-vae")

                # ── ADetailer 插件 ──
                with Collapsible(title=tr("ADetailer 局部修复 (插件)"), collapsed=False, id="sect-adetailer"):
                    with Vertical(classes="contents-pad"):
                        with Horizontal(classes="hr-row"):
                            yield Checkbox(tr("自动修脸"), id="ad-face-enable")
                            yield Select([("", tr("不使用 / 默认"))], prompt=tr("修脸模型"), id="ad-face-model", allow_blank=False)
                        with Horizontal(classes="hr-row"):
                            yield Checkbox(tr("自动修手"), id="ad-hand-enable")
                            yield Select([("", tr("不使用 / 默认"))], prompt=tr("修手模型"), id="ad-hand-model", allow_blank=False)

            # ────── 右: 输出面板 ──────
            with Vertical(id="output-panel"):
                yield Button(f"{NF.BOLT} {tr('生成图片  (Ctrl+G)')}", id="generate")
                yield Static(tr("等待连接..."), id="status-display")

                yield Label(tr("配置预设"), classes="panel-title")
                yield Select([], prompt=tr("选择配置..."), id="config-select", allow_blank=True)
                with Horizontal(classes="config-row"):
                    yield Input("", placeholder=tr("新配置名 (留空=覆盖当前)"), id="config-name")
                    yield Button(tr("保存"), id="save-config")

                yield Rule()
                yield Label(tr("生成进度"), classes="panel-title")
                yield ProgressBar(id="progress", total=100, show_eta=False)
                yield Static("", id="eta-display")

                yield Label(tr("输出预览"), classes="panel-title")
                yield ImagePreview(tr("无预览"), id="t2i-preview", max_w=46, max_h=16)

                yield Label(tr("输出日志"), classes="panel-title")
                yield RichLog(id="output-log", highlight=True, markup=True, wrap=True)

        # ────── 底部按钮栏 ──────
        with Horizontal(id="button-bar"):
            yield Button(f"{NF.REFRESH} {tr('刷新模型 (Ctrl+R)')}", id="refresh")
            yield Button(f"{NF.SAVE} {tr('保存配置 (Ctrl+S)')}", id="save-config-bottom")
            yield Button(f"{NF.QUIT} {tr('退出 (Ctrl+Q)')}", id="quit", variant="error")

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
        self.output_log = self.query_one("#output-log", RichLog)
        self.progress_bar = self.query_one("#progress", ProgressBar)
        self.eta_display = self.query_one("#eta-display", Static)
        self.status_display = self.query_one("#status-display", Static)
        self.lora_container = self.query_one("#lora-container", Vertical)
        self.lora_info = self.query_one("#lora-info", Static)
        self.gen_btn = self.query_one("#generate", Button)
        self.refresh_btn = self.query_one("#refresh", Button)

        self.output_log.write("[bold cyan]SD WebUI 文生图 TUI 已启动[/]")
        self.output_log.write(f"  API: {API_BASE}")
        self.output_log.write(f"  {tr('输出目录')}: {os.path.abspath(OUTPUT_DIR)}")
        self.output_log.write(f"  {tr('配置目录')}: {os.path.abspath(CONFIG_DIR)}")
        self.output_log.write("[dim]Ctrl+G 生成 | Ctrl+R 刷新 | Ctrl+S 保存 | Ctrl+Q 退出[/]")
        self.output_log.write("---")

        try:
            self.query_one("#prompt", TextArea).focus()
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

                opts, models, modules, loras, samplers, schedulers, ad, upscalers = await asyncio.gather(
                    client.get_json("/sdapi/v1/options", {}),
                    client.get_json("/sdapi/v1/sd-models", []),
                    client.get_json("/sdapi/v1/sd-modules", []),
                    client.get_json("/sdapi/v1/loras", []),
                    client.get_json("/sdapi/v1/samplers", []),
                    client.get_json("/sdapi/v1/schedulers", []),
                    client.get_json("/adetailer/v1/ad_model", []),
                    client.get_json("/sdapi/v1/upscalers", []),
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
            # ADetailer 模型列表: 兼容 dict 和 list 两种返回格式
            if isinstance(ad, dict):
                ad_models = ad.get("ad_model", [])
            else:
                ad_models = ad or []
            self._ad_models = [str(m) for m in ad_models if m]
            # 放大模型: 从 API 获取实际列表, 兜底保留 "Latent"
            self._upscalers = ["Latent"]
            if upscalers and isinstance(upscalers, list):
                names = [u.get("name", "") for u in upscalers if isinstance(u, dict) and u.get("name")]
                if names:
                    self._upscalers = names
            self._text_encoders, self._vaes = self._split_modules(modules)
            self._families = {
                k.replace("forge_checkpoint_", ""): v
                for k, v in (opts or {}).items()
                if k.startswith("forge_checkpoint_") and v
            }
            self._preset = str((opts or {}).get("forge_preset", "sd") or "sd")

            await self._populate_model_selects(opts or {})
            await self._populate_sampler_selects()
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
                self._refresh_config_select(select=DEFAULT_CONFIG)

            self.output_log.write("---")
            self.output_log.write(f"[dim]{tr('参数已就绪, 点击「生成图片」或按 Ctrl+G')}[/]")
        except Exception as e:
            self.output_log.write(f"[red]{tr('API 加载失败, 请检查服务是否启动')}: {e}[/]")
            self.status_display.update(tr("API 加载失败, 请检查服务是否启动"))
        finally:
            self.refresh_btn.disabled = False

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

    async def _populate_model_selects(self, opts: dict) -> None:
        ckpt_select = self.query_one("#checkpoint", Select)
        ckpt_opts = []
        for m in self._checkpoints:
            fname = os.path.basename(str(m.get("filename", "")))
            ckpt_opts.append((fname, fname))
        if ckpt_opts:
            ckpt_select.set_options(ckpt_opts)
        else:
            ckpt_select.set_options([("", tr("无可用模型"))])
        current_model = str(opts.get("sd_model_checkpoint", "") or "")
        try:
            ckpt_select.value = current_model
        except Exception:
            if ckpt_opts:
                ckpt_select.value = ckpt_opts[0][0]
        ckpt_select.prompt = tr("主模型")

        # 填充附加模块多选列表 (Text Encoder + VAE 合并)
        modules_list = self.query_one("#modules-list", SelectionList)
        module_options: list[tuple[str, str, bool]] = []
        # 当前已启用的附加模块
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

        clip_skip = opts.get("CLIP_stop_at_last_layers", 2)
        try:
            self.query_one("#clip-skip", Input).value = str(int(float(clip_skip)))
        except (ValueError, TypeError):
            self.query_one("#clip-skip", Input).value = "2"

    def _apply_model_defaults(self) -> None:
        d = self._defaults

        def match_value(select_id: str, option_val: Any) -> None:
            if not option_val:
                return
            sel = self.query_one(select_id, Select)
            target = str(option_val)
            for _, opt in sel._options:
                if str(opt).lower() == target.lower():
                    sel.value = opt
                    return

        try:
            steps = d.get("anima_t2i_step")
            if steps:
                self.query_one("#steps", Input).value = str(int(float(steps)))
            cfg = d.get("anima_t2i_cfg")
            if cfg:
                self.query_one("#cfg-scale", Input).value = str(cfg)
            dcfg = d.get("anima_t2i_dcfg")
            if dcfg:
                self.query_one("#dcfg-scale", Input).value = str(dcfg)
            match_value("#sampler", d.get("anima_t2i_sampler"))
            match_value("#scheduler", d.get("anima_t2i_scheduler"))
        except Exception:
            pass

    async def _populate_sampler_selects(self) -> None:
        self.query_one("#sampler", Select).set_options([(s, s) for s in self._samplers])
        self.query_one("#scheduler", Select).set_options([(s, s) for s in self._schedulers])
        # 放大模型: 从 API 获取的实际列表
        self.query_one("#hr-upscaler", Select).set_options([(s, s) for s in self._upscalers])

    async def _populate_adetailer_selects(self) -> None:
        face_models = [m for m in self._ad_models if "face" in m.lower() or "landmark" in m.lower()]
        hand_models = [m for m in self._ad_models if "hand" in m.lower()]
        if not face_models:
            face_models = list(self._ad_models)
        if not hand_models:
            hand_models = list(self._ad_models)

        face_sel = self.query_one("#ad-face-model", Select)
        face_sel.set_options([("", tr("不使用 / 默认"))] + [(m, m) for m in face_models])
        try:
            face_sel.value = AD_FACE_DEFAULT if AD_FACE_DEFAULT in face_models else (
                face_models[0] if face_models else ""
            )
        except Exception:
            face_sel.value = ""
        face_sel.prompt = tr("修脸模型")

        hand_sel = self.query_one("#ad-hand-model", Select)
        hand_sel.set_options([("", tr("不使用 / 默认"))] + [(m, m) for m in hand_models])
        try:
            hand_sel.value = AD_HAND_DEFAULT if AD_HAND_DEFAULT in hand_models else (
                hand_models[0] if hand_models else ""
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

        # ── 保存 id→完整名 映射 (用于后续获取选中 LoRA) ──
        self._lora_names = {}
        for i, lora in enumerate(lora_list):
            name = lora.get("name", "")
            if name:
                self._lora_names[str(i)] = name

        # ── 按目录路径构建树形结构 ──
        # LoRA name 可能包含路径分隔符 (如 "anime/style/lora_name")
        # 将同名路径的 LoRA 分组到嵌套 Collapsible 中
        tree: dict[str, Any] = {}  # 嵌套字典: folder -> {subfolder -> ... -> [lora_items]}
        root_loras: list[tuple[int, str]] = []  # 根级 LoRA (无路径分隔)

        for i, lora in enumerate(lora_list):
            name = lora.get("name", "")
            if not name:
                continue
            # 统一路径分隔符
            clean_name = name.replace("\\", "/")
            if "/" in clean_name:
                parts = clean_name.split("/")
                folder_path = parts[:-1]
                lora_display = parts[-1]
                # 在 tree 中创建嵌套结构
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

        # ── 递归渲染树形结构 ──
        async def _render_folder(folder_name: str, subtree: dict, depth: int) -> Collapsible:
            """渲染一个文件夹 (Collapsible), 内含子文件夹和 LoRA 叶子."""
            col = Collapsible(
                title=f"📁 {folder_name}",
                collapsed=(depth >= 1),  # 深层默认折叠
                classes="lora-folder",
            )
            # 先挂载 Collapsible 到父容器
            # 子内容需要在 compose 后挂载
            return col

        async def _build_folder_content(container: Vertical, subtree: dict, depth: int) -> None:
            """向 container 中挂载子文件夹和 LoRA 叶子."""
            # 先渲染子文件夹 (排序)
            for folder_name in sorted(k for k in subtree if k != "_loras"):
                sub = subtree[folder_name]
            col = Collapsible(
                title=f"{NF.FOLDER} {folder_name}",
                collapsed=(depth >= 1),
                classes="lora-folder",
            )
            await container.mount(col)
            # Collapsible 的内容容器
            inner = Vertical()
            await col.mount(inner)
            await _build_folder_content(inner, sub, depth + 1)

            # 再渲染当前文件夹的 LoRA 叶子
            for idx, full_name, display_name in subtree.get("_loras", []):
                row = Horizontal(classes="lora-leaf")
                cb = Checkbox(display_name, id=f"lora-cb-{idx}")
                wt = Input("1.0", placeholder="权重", id=f"lora-wt-{idx}", type="number")
                await container.mount(row)
                await row.mount(cb, wt)

        # 渲染根级文件夹
        for folder_name in sorted(k for k in tree if k != "_loras"):
            sub = tree[folder_name]
            col = Collapsible(
                title=f"{NF.FOLDER} {folder_name}",
                collapsed=False,  # 根级文件夹默认展开
                classes="lora-folder",
            )
            await self.lora_container.mount(col)
            inner = Vertical()
            await col.mount(inner)
            await _build_folder_content(inner, sub, 1)

        # 渲染根级 LoRA (无文件夹)
        for idx, name in root_loras:
            row = Horizontal(classes="lora-row")
            cb = Checkbox(name, id=f"lora-cb-{idx}")
            wt = Input("1.0", placeholder="权重", id=f"lora-wt-{idx}", type="number")
            await self.lora_container.mount(row)
            await row.mount(cb, wt)

        self._update_lora_summary()

    def _update_lora_summary(self) -> None:
        try:
            summary = self.query_one("#lora-summary", Static)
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
        if cb.id and cb.id.startswith("lora-cb-"):
            self._update_lora_summary()

    def on_input_changed(self, event: Input.Changed) -> None:
        inp = event.input
        if inp.id and inp.id.startswith("lora-wt-"):
            self._update_lora_summary()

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
            sel = self.query_one("#config-select", Select)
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
            """恢复 Select 的值; fallback_first=True 时若值不存在则选第一个可用项."""
            try:
                val = cfg.get(key)
                sel = self.query_one(wid, Select)
                if val:
                    target = str(val)
                    for _, opt in sel._options:
                        if str(opt).lower() == target.lower():
                            sel.value = opt
                            return
                # 值不存在或为空: 若要求回退, 选第一个非空选项
                if fallback_first:
                    for _, opt in sel._options:
                        if str(opt):
                            sel.value = opt
                            return
            except Exception:
                pass

        try:
            self.query_one("#prompt", TextArea).text = str(cfg.get("prompt", ""))
        except Exception:
            pass
        try:
            self.query_one("#neg-prompt", TextArea).text = str(cfg.get("negative_prompt", ""))
        except Exception:
            pass

        for wid, key in (
            ("#steps", "steps"), ("#cfg-scale", "cfg_scale"), ("#dcfg-scale", "dcfg_scale"),
            ("#sigma-shift", "sigma_shift"), ("#seed", "seed"), ("#n-iter", "n_iter"),
            ("#batch-size", "batch_size"), ("#width", "width"), ("#height", "height"),
            ("#clip-skip", "clip_skip"), ("#hr-scale", "hr_scale"), ("#denoising", "denoising"),
        ):
            set_input(wid, key)
        set_select("#sampler", "sampler", fallback_first=True)
        set_select("#scheduler", "scheduler", fallback_first=True)
        # 模型类: 保存的值不存在时回退到第一个可用项
        set_select("#checkpoint", "checkpoint", fallback_first=True)
        # 恢复附加模块多选
        try:
            modules_list = self.query_one("#modules-list", SelectionList)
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
        set_select("#hr-upscaler", "hr_upscaler")

        try:
            self.query_one("#enable-hr", Checkbox).value = bool(cfg.get("enable_hr", False))
        except Exception:
            pass

        try:
            loras = cfg.get("loras", [])
            # 通过 _lora_names 映射查找对应的 Checkbox
            for idx_str, full_name in self._lora_names.items():
                cb_id = f"lora-cb-{idx_str}"
                wt_id = f"lora-wt-{idx_str}"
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
            self.query_one("#ad-face-enable", Checkbox).value = bool(ad.get("face_enabled", False))
            self.query_one("#ad-hand-enable", Checkbox).value = bool(ad.get("hand_enabled", False))
            set_select("#ad-face-model", "face_model")
            set_select("#ad-hand-model", "hand_model")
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

    def _collect_config(self) -> dict:
        def v(wid: str) -> str:
            try:
                return str(self.query_one(wid, Input).value)
            except Exception:
                return ""

        def sv(wid: str) -> str:
            return self._select_str(wid)

        try:
            ad = {
                "face_enabled": bool(self.query_one("#ad-face-enable", Checkbox).value),
                "face_model": sv("#ad-face-model"),
                "hand_enabled": bool(self.query_one("#ad-hand-enable", Checkbox).value),
                "hand_model": sv("#ad-hand-model"),
            }
        except Exception:
            ad = {}

        return {
            "prompt": self.query_one("#prompt", TextArea).text,
            "negative_prompt": self.query_one("#neg-prompt", TextArea).text,
            "steps": v("#steps"),
            "cfg_scale": v("#cfg-scale"),
            "dcfg_scale": v("#dcfg-scale"),
            "sigma_shift": v("#sigma-shift"),
            "seed": v("#seed"),
            "n_iter": v("#n-iter"),
            "batch_size": v("#batch-size"),
            "width": v("#width"),
            "height": v("#height"),
            "sampler": sv("#sampler"),
            "scheduler": sv("#scheduler"),
            "checkpoint": sv("#checkpoint"),
            "additional_modules": list(self.query_one("#modules-list", SelectionList).selected),
            "clip_skip": v("#clip-skip"),
            "enable_hr": bool(self.query_one("#enable-hr", Checkbox).value),
            "hr_scale": v("#hr-scale"),
            "hr_upscaler": sv("#hr-upscaler"),
            "denoising": v("#denoising"),
            "adetailer": ad,
            "loras": self._get_selected_loras(),
            "saved_at": datetime.now().isoformat(),
        }

    def _save_current_config(self) -> None:
        try:
            cfg = self._collect_config()
            cfg.pop("saved_at", None)
            name = str(self.query_one("#config-name", Input).value).strip()
            if name:
                fname = name if name.lower().endswith(".json") else f"{name}.json"
            else:
                sel_val = str(self.query_one("#config-select", Select).value or "")
                fname = sel_val if sel_val.lower().endswith(".json") else DEFAULT_CONFIG
            os.makedirs(CONFIG_DIR, exist_ok=True)
            path = os.path.join(CONFIG_DIR, fname)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
            self.query_one("#config-name", Input).value = ""
            self._refresh_config_select(select=fname)
            self.output_log.write(f"[green]{tr('配置已保存')}: {path}[/]")
        except Exception as e:
            self.output_log.write(f"[red]{tr('保存配置失败')}: {e}[/]")

    def _save_last_config(self) -> None:
        try:
            cfg = self._collect_config()
            cfg.pop("saved_at", None)
            os.makedirs(CONFIG_DIR, exist_ok=True)
            path = os.path.join(CONFIG_DIR, LAST_CONFIG)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _restore_last_config(self) -> bool:
        path = os.path.join(CONFIG_DIR, LAST_CONFIG)
        cfg = self._load_config_file(path)
        if not cfg:
            return False
        self._apply_config(cfg)
        self._refresh_config_select(select=LAST_CONFIG)
        self.output_log.write(f"[green]{tr('已恢复上次运行参数')}: {path}[/]")
        return True

    # ═══════════════════════════════════════════════════════
    # 事件 / 快捷键
    # ═══════════════════════════════════════════════════════

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "resolution":
            val = event.value
            if isinstance(val, tuple) and len(val) == 2:
                w, h = val
                if w > 0 and h > 0:
                    self.query_one("#width", Input).value = str(w)
                    self.query_one("#height", Input).value = str(h)
        elif event.select.id == "config-select":
            val = str(event.value or "")
            if val.lower().endswith(".json"):
                path = os.path.join(CONFIG_DIR, val)
                cfg = self._load_config_file(path)
                if cfg:
                    self._apply_config(cfg)
                    self.output_log.write(f"[green]{tr('已加载配置')}: {val}[/]")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn = event.button.id
        if btn in ("generate",):
            self.action_generate()
        elif btn in ("refresh",):
            self.action_refresh()
        elif btn in ("save-config", "save-config-bottom"):
            self.action_save_config()
        elif btn == "quit":
            self.action_quit()
        elif btn == "clear-prompt":
            try:
                self.query_one("#prompt", TextArea).text = ""
            except Exception:
                pass
        elif btn == "clear-neg":
            try:
                self.query_one("#neg-prompt", TextArea).text = ""
            except Exception:
                pass

    def action_generate(self) -> None:
        self._gen_task = asyncio.create_task(self._run_generation())

    def action_refresh(self) -> None:
        self.refresh_btn.disabled = True
        self.load_api_data()

    def action_save_config(self) -> None:
        self._save_current_config()

    def action_quit(self) -> None:
        self.app.exit()

    # ═══════════════════════════════════════════════════════
    # 生成图片
    # ═══════════════════════════════════════════════════════

    async def _run_generation(self) -> None:
        if self.generating:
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
                    response = await http.post("/sdapi/v1/txt2img", json=payload)
                finally:
                    if self._poll_task:
                        self._poll_task.cancel()
                        self._poll_task = None

                if response.status_code != 200:
                    self.output_log.write(f"[red]{tr('请求失败')}: HTTP {response.status_code}[/]")
                    self.output_log.write(f"[red]{response.text[:500]}[/]")
                    self.eta_display.update(tr("生成失败"))
                    return

                result = response.json()
                await self._process_results(result, payload)

        except asyncio.CancelledError:
            self.output_log.write(f"[yellow]{tr('生成被取消')}[/]")
        except httpx.TimeoutException:
            self.output_log.write(f"[red]{tr('请求超时, 请检查尺寸/步数是否过大')}[/]")
        except httpx.ConnectError:
            self.output_log.write(f"[red]{tr('无法连接')} {SD_WEBUI_URL}, {tr('请确认 API 已启动')}[/]")
        except Exception as exc:
            self.output_log.write(f"[red]{tr('发生错误')}: {exc}[/]")
        finally:
            self.generating = False
            self.eta_display.update("")

    async def _check_api(self) -> bool:
        try:
            async with SDClient(SD_WEBUI_URL, timeout=5) as c:
                r = await c.http.get("/sdapi/v1/sd-models")
                return r.status_code == 200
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
            prompt = self.query_one("#prompt", TextArea).text.strip()
            neg = self.query_one("#neg-prompt", TextArea).text.strip()
            steps = int(self.query_one("#steps", Input).value)
            cfg = float(self.query_one("#cfg-scale", Input).value)
            dcfg = float(self.query_one("#dcfg-scale", Input).value)
            sigma_shift = float(self.query_one("#sigma-shift", Input).value)
            width = int(self.query_one("#width", Input).value)
            height = int(self.query_one("#height", Input).value)
            seed = int(self.query_one("#seed", Input).value)
            n_iter = int(self.query_one("#n-iter", Input).value)
            batch = int(self.query_one("#batch-size", Input).value)
            sampler = self._select_str("#sampler", "ER SDE")
            scheduler = self._select_str("#scheduler", "beta")
            clip_skip = int(float(self.query_one("#clip-skip", Input).value))
            ckpt = self._select_str("#checkpoint")
            hr_enabled = self.query_one("#enable-hr", Checkbox).value
            hr_scale = float(self.query_one("#hr-scale", Input).value) if hr_enabled else 2.0
            hr_upscaler = self._select_str("#hr-upscaler", "Latent")
            denoising = float(self.query_one("#denoising", Input).value)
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
            modules_list = self.query_one("#modules-list", SelectionList)
            selected_basenames = modules_list.selected
            for basename in selected_basenames:
                if basename.startswith("__"):
                    continue
                path = self._basename_to_path(self._text_encoders + self._vaes, basename)
                if path:
                    additional_modules.append(path)
        except Exception:
            pass

        override_settings: dict[str, Any] = {"CLIP_stop_at_last_layers": clip_skip}
        if ckpt:
            override_settings["sd_model_checkpoint"] = ckpt
            override_settings["forge_preset"] = preset
        if additional_modules:
            override_settings["forge_additional_modules"] = additional_modules

        payload: dict[str, Any] = {
            "prompt": full_prompt,
            "negative_prompt": neg,
            "steps": steps,
            "cfg_scale": cfg,
            "distilled_cfg_scale": dcfg,
            "sigma_shift": sigma_shift,
            "width": width,
            "height": height,
            "seed": seed,
            "batch_size": batch,
            "n_iter": n_iter,
            "sampler_name": sampler,
            "scheduler": scheduler,
            "restore_faces": False,
            "enable_hr": hr_enabled,
            "hr_scale": hr_scale,
            "hr_upscaler": hr_upscaler,
            "denoising_strength": denoising,
            "override_settings": override_settings,
            "override_settings_restore_afterwards": True,
        }

        # Never OOM Integrated
        alwayson_scripts: dict[str, Any] = {}
        try:
            neveroom_unet = self.query_one("#neveroom-unet", Checkbox).value
            neveroom_vae = self.query_one("#neveroom-vae", Checkbox).value
            if neveroom_unet or neveroom_vae:
                neveroom_cfg: dict[str, Any] = {}
                if neveroom_unet:
                    neveroom_cfg["enabled_unet"] = True
                if neveroom_vae:
                    neveroom_cfg["enabled_vae"] = True
                alwayson_scripts["Never OOM Integrated"] = neveroom_cfg
        except Exception:
            pass

        ad_args: list[list[Any]] = []
        try:
            face_en = self.query_one("#ad-face-enable", Checkbox).value
            hand_en = self.query_one("#ad-hand-enable", Checkbox).value
            if face_en:
                face_model = self._select_str("#ad-face-model")
                ad_args.append(self._ad_arg(face_model or AD_FACE_DEFAULT))
            if hand_en:
                hand_model = self._select_str("#ad-hand-model")
                ad_args.append(self._ad_arg(hand_model or AD_HAND_DEFAULT))
        except Exception:
            pass
        if ad_args:
            alwayson_scripts["ADetailer"] = {"args": ad_args}

        if alwayson_scripts:
            payload["alwayson_scripts"] = alwayson_scripts

        self.output_log.write(f"[dim]{tr('提示词')}: {full_prompt[:100]}{'...' if len(full_prompt) > 100 else ''}[/]")
        self.output_log.write(
            f"[dim]Steps={steps} CFG={cfg} DCFG={dcfg} Shift={sigma_shift} "
            f"{width}x{height} Seed={seed} Batch={n_iter}x{batch}[/]"
        )
        self.output_log.write(f"[dim]{tr('采样器')}={sampler} Schedule={scheduler} {tr('预设')}={preset}[/]")
        if ckpt:
            self.output_log.write(f"[dim]{tr('模型')}: {ckpt}[/]")
        if additional_modules:
            self.output_log.write(f"[dim]{tr('附加模块')}: {', '.join(os.path.basename(p) for p in additional_modules)}[/]")
        if selected_loras:
            self.output_log.write(f"[dim]LoRA: {', '.join(f'{n}@{w}' for n, w in selected_loras)}[/]")
        if hr_enabled:
            self.output_log.write(f"[dim]HR Fix: {hr_scale}x {hr_upscaler} denoise={denoising}[/]")
        if ad_args:
            self.output_log.write(
                f"[dim]ADetailer: {', '.join(str(a[0]) for a in ad_args)} "
                f"(steps={AD_DEFAULTS['ad_steps']}, cfg={AD_DEFAULTS['ad_cfg_scale']}, "
                f"denoise={AD_DEFAULTS['ad_denoising_strength']})[/]"
            )
        return payload

    def _basename_to_path(self, module_list: list[dict], basename: str) -> str:
        if not basename:
            return ""
        for m in module_list:
            if os.path.basename(str(m.get("filename", ""))) == basename:
                return str(m.get("filename", ""))
        return ""

    def _get_selected_loras(self) -> list[tuple[str, float]]:
        """递归查找所有选中的 LoRA (支持嵌套在 Collapsible 文件夹中).

        注意: Checkbox 的 label 是显示名 (可能截断路径), 但 id 编码了原始索引,
        我们通过 _lora_names 字典保存 id→完整名 映射。
        """
        result: list[tuple[str, float]] = []
        # 查找 lora_container 内所有 lora-cb-* Checkbox
        try:
            checkboxes = self.lora_container.query(".lora-leaf Checkbox, .lora-row Checkbox")
        except Exception:
            checkboxes = []
        for cb in checkboxes:
            if not cb.value:
                continue
            # 从 id 提取索引, 查找完整名
            if cb.id and cb.id.startswith("lora-cb-"):
                idx_str = cb.id[len("lora-cb-"):]
                name = self._lora_names.get(idx_str, str(cb.label))
            else:
                name = str(cb.label)
            # 查找同一行的 Input 权重
            try:
                wt_inp = cb.parent.query_one(Input)
                weight = float(wt_inp.value)
            except (ValueError, TypeError, Exception):
                weight = 1.0
            result.append((name, weight))
        return result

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
        sampler_used = info.get("sampler_name", payload.get("sampler_name", ""))

        os.makedirs(OUTPUT_DIR, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        images = result.get("images", [])

        self.output_log.write(f"[bold green]{tr('生成完成')}[/]")
        self.output_log.write(f"  {tr('种子')}: {seed_used}")
        self.output_log.write(f"  {tr('模型')}: {model_name}")
        self.output_log.write(f"  {tr('采样器')}: {sampler_used}")
        self.output_log.write(f"  {tr('数量')}: {len(images)}")

        try:
            preview = self.query_one("#t2i-preview", ImagePreview)
        except Exception:
            preview = None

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
                filename = f"{timestamp}_seed{seed_used}_{i + 1}.{ext}"
                filepath = os.path.join(OUTPUT_DIR, filename)
                image.save(filepath, format=PIL_FORMAT)
                self.output_log.write(f"  [green]{tr('图片')} {i + 1}: {filepath}[/]")
                if preview is not None and i == 0:
                    preview.set_image(image)

                info_path = filepath.replace(f".{ext}", "_params.json")
                save_params = {
                    "prompt": payload["prompt"],
                    "negative_prompt": payload["negative_prompt"],
                    "steps": payload["steps"],
                    "cfg_scale": payload["cfg_scale"],
                    "distilled_cfg_scale": payload.get("distilled_cfg_scale", 0),
                    "sigma_shift": payload.get("sigma_shift", 0),
                    "width": payload["width"],
                    "height": payload["height"],
                    "seed": seed_used,
                    "n_iter": payload.get("n_iter", 1),
                    "batch_size": payload.get("batch_size", 1),
                    "sampler": payload.get("sampler_name", ""),
                    "scheduler": payload.get("scheduler", ""),
                    "model": model_name,
                    "timestamp": timestamp,
                    "override_settings": payload.get("override_settings", {}),
                    "alwayson_scripts": payload.get("alwayson_scripts", {}),
                }
                with open(info_path, "w", encoding="utf-8") as f:
                    json.dump(save_params, f, ensure_ascii=False, indent=2)
            except Exception as e:
                self.output_log.write(f"[red]{tr('保存图片失败')} {i + 1}: {e}[/]")

        self.output_log.write(f"[green]{tr('已保存到')}: {os.path.abspath(OUTPUT_DIR)}[/]")
        self._save_last_config()


# ════════════════════════════════════════════════════════════
# 独立运行入口 (python t2i.py)
# ════════════════════════════════════════════════════════════


class T2IApp(_ClipboardMixin, App[None]):
    """独立运行的文生图应用."""

    TITLE = "SD WebUI 文生图 - ForgeUI Neo"
    SUB_TITLE = "Text-to-Image"

    BINDINGS = [
        Binding("ctrl+q", "quit", "退出", priority=True),
        Binding("ctrl+p", "command_palette", "命令面板"),
    ]

    CSS = APP_CSS + T2I_CSS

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
        yield T2IPane(id="t2i-pane")
        yield Footer()


def main() -> None:
    T2IApp(driver_class=_pick_driver_class()).run()


if __name__ == "__main__":
    main()
