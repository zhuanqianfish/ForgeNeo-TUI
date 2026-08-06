#!/usr/bin/env python
"""
SD WebUI 文生图 TUI — ForgeUI Neo 专用版
==========================================
支持 Anima / Qwen 系模型 (text_encoder + VAE 通过 forge_additional_modules 加载)

布局参考 ForgeUI Neo (左侧自上而下, 与 Web 端一致):
  主参数组(模型选择 → 正向/负面提示词 → 生成参数/高清修复) → LoRA → ADetailer
  右侧: 生成按钮 + 配置预设 + 生成进度 + 输出日志

功能:
  • 交互式修改全部生成参数 (无需改代码)
  • Checkpoint / Text Encoder / VAE / LoRA 选择
  • 采样器、Schedule Type 从 API 动态加载
  • Shift (sigma_shift) / CFG / 蒸馏CFG / Seed / Batch Count / Batch Size
  • 分辨率预设一键切换
  • ADetailer 局部修复 (自动修脸 / 修手 / 模型选择)
  • 配置预设: configs/*.json 下拉选择 + 保存, 默认 t2i_config.json
  • 自动记忆上次运行参数 (configs/last_run.json), 重启后自动恢复
  • 实时生成进度条 + 步骤/ETA 显示
  • 快捷键: Ctrl+G 生成 | Ctrl+R 刷新 | Ctrl+S 保存 | Ctrl+Q 退出

用法:
    python t2i.py

依赖:
    pip install textual httpx pillow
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
    Static,
    TextArea,
)

# ════════════════════════════════════════════════════════════
# 配置
# ════════════════════════════════════════════════════════════

SD_WEBUI_URL = "http://127.0.0.1:7860"
API_BASE = f"{SD_WEBUI_URL}/sdapi/v1"
OUTPUT_DIR = "outputs"
CONFIG_DIR = "configs"
DEFAULT_CONFIG = "t2i_config.json"
# 记住上次运行参数: 退出/生成后写入, 下次启动时自动恢复
LAST_CONFIG = "last_run.json"

DEFAULT_PROMPT = (
    "a beautiful girl walking in a garden, cherry blossoms, "
    "spring, soft lighting, photorealistic, 8k, highly detailed"
)
DEFAULT_NEG_PROMPT = (
    "ugly, blurry, low quality, deformed, bad anatomy, "
    "disfigured, watermark, text"
)

# 若 API 获取失败时的兜底列表
FALLBACK_SAMPLERS = ["ER SDE", "DPM++ 2M", "Euler a", "Euler", "LCM", "DDIM", "UniPC"]
FALLBACK_SCHEDULERS = ["beta", "automatic", "karras", "normal", "exponential", "turbo"]

# ADetailer 默认参数 (内部使用, 不在界面展开)
AD_DEFAULTS = {
    "ad_confidence": 0.3,
    "ad_mask_k_largest": 0,
    "ad_steps": 20,
    "ad_cfg_scale": 4.0,
    "ad_denoising_strength": 0.35,
    "ad_inpaint_only_masked": True,
    "ad_inpaint_only_masked_padding": 32,
}
AD_FACE_DEFAULT = "face_yolov8n.pt"
AD_HAND_DEFAULT = "hand_yolov8n.pt"

# 分辨率预设: (显示名, (宽, 高)); (0,0) 表示自定义
RESOLUTIONS: list[tuple[str, tuple[int, int]]] = [
    ("1024 x 1024  (1:1)", (1024, 1024)),
    ("832 x 1216   (竖版 2:3)", (832, 1216)),
    ("1216 x 832   (横版 3:2)", (1216, 832)),
    ("768 x 768    (1:1)", (768, 768)),
    ("512 x 512    (1:1)", (512, 512)),
    ("自定义", (0, 0)),
]

# ════════════════════════════════════════════════════════════
# TUI 应用
# ════════════════════════════════════════════════════════════


class T2IApp(App[None]):
    """ForgeUI Neo 文生图 Textual TUI"""

    TITLE = "SD WebUI 文生图 - ForgeUI Neo"

    BINDINGS = [
        Binding("ctrl+g", "generate", "生成", priority=True),
        Binding("ctrl+r", "refresh", "刷新", priority=True),
        Binding("ctrl+s", "save_config", "保存", priority=True),
        Binding("ctrl+q", "quit", "退出", priority=True),
    ]

    # ── 现代撞色配色方案 (深底 + 高对比强调色) ──
    CSS = """
    Screen {
        background: #0b1220;
    }

    #main-layout {
        height: 1fr;
    }

    /* ── 左: 参数面板 ── */
    #param-panel {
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
    #output-panel {
        width: 45%;
        height: 100%;
        border: solid #1e293b;
        padding: 0 1;
    }

    /* ── 主参数组 (模型选择 + 提示词 + 生成参数, 合并为一个分组) ── */
    #t2i-group {
        border: round #22d3ee 45%;
        background: #0f1626 60%;
        padding: 1;
        margin: 1 0 1 0;
        /* 关键: 默认 Vertical 为 1fr 会被兄弟分区挤压, 必须 auto 按内容自适应 */
        height: auto;
    }
    .sec-label {
        color: #7dd3fc;
        text-style: bold;
        margin-top: 1;
    }
    TextArea {
        border: solid #334155;
        background: #0d1526;
        padding: 0 1;
        color: #e2e8f0;
    }
    TextArea:focus {
        border: solid #22d3ee;
    }
    /* 正向提示词默认 6 行, 负面提示词默认 3 行 */
    #prompt {
        height: 6;
    }
    #neg-prompt {
        height: 3;
    }

    /* ── 可折叠分区 (LoRA / ADetailer) ── */
    Collapsible {
        margin: 0 0 1 0;
        border: round #334155;
        background: #0f1626 60%;
    }
    CollapsibleTitle {
        color: #e2e8f0;
        text-style: bold;
        padding: 0 1;
        background: #1e293b;
    }
    CollapsibleTitle:hover {
        background: #2b3b52;
    }
    CollapsibleTitle:focus {
        background: #22d3ee 35%;
    }
    /* 分区撞色标题 */
    #sect-lora > CollapsibleTitle { color: #34d399; }
    #sect-adetailer > CollapsibleTitle { color: #fb923c; }
    #sect-lora { border: round #34d399 45%; }
    #sect-adetailer { border: round #fb923c 45%; }

    /* ── 主参数组内部: 采样器/调度器一行 (默认 Horizontal 为 1fr 会塌陷, 必须 auto) ── */
    #t2i-group > Horizontal {
        height: auto;
    }

    /* ── 模型选择: 三列一行 ── */
    .model-row {
        height: auto;
        margin-bottom: 1;
    }
    .model-cell {
        width: 1fr;
        /* 默认 Vertical 高度为 1fr, 在 auto 高度的父级里会撑满,
           导致整组被拉高; 必须 auto 按内容自适应 */
        height: auto;
    }
    .model-cell .param-label {
        margin-top: 0;
    }
    .model-cell Select,
    .model-cell Input {
        width: 100%;
    }

    .contents-pad {
        padding: 1;
    }

    /* ── 参数网格 ── */
    .param-grid {
        grid-size: 2;
        grid-gutter: 1 1;
        height: auto;
    }
    .param-cell {
        height: auto;
    }
    .param-cell Input {
        width: 100%;
    }
    .param-cell Select {
        width: 100%;
    }
    .param-label {
        color: #94a3b8;
        margin-top: 1;
    }

    /* ── 输入控件 ── */
    Input {
        border: tall #334155;
        background: #0d1526;
        color: #e2e8f0;
    }
    Input:focus {
        border: tall #22d3ee;
    }
    Select {
        margin-bottom: 1;
        background: #0d1526;
    }

    /* ── 配置行 ── */
    .config-row {
        height: auto;
        margin-bottom: 1;
    }
    .config-row Input {
        width: 1fr;
    }
    .config-row Button {
        width: 16;
        margin-left: 1;
    }

    /* ── LoRA 行 ── */
    .lora-row {
        height: 3;
        margin-bottom: 0;
    }
    .lora-row Checkbox {
        width: 62%;
        padding: 0 1;
    }
    .lora-row Input {
        width: 30%;
    }

    /* ── LoRA 已选摘要 (折叠时也常驻显示, 稍小/弱化字体) ── */
    #lora-summary {
        height: auto;
        min-height: 1;
        color: #64748b;
        text-style: italic;
        padding: 0 1;
        margin: 0 0 1 0;
        background: #0d1526 60%;
        border: round #334155;
    }

    /* ── 高清修复 / ADetailer 行 ── */
    .hr-row {
        height: auto;
        margin-bottom: 1;
    }
    .hr-row Checkbox {
        width: 40%;
    }
    .hr-row Input,
    .hr-row Select {
        width: 50%;
    }

    /* ── 右侧面板 ── */
    .panel-title {
        color: #94a3b8;
        text-style: bold;
        margin-top: 1;
    }
    #generate {
        width: 100%;
        height: 3;
        background: #10b981;
        color: #052e22;
        text-style: bold;
        border: round #34d399;
        margin-top: 1;
    }
    #generate:hover {
        background: #34d399;
    }
    #generate:disabled {
        background: #1e293b;
        color: #64748b;
        border: round #334155;
    }
    #status-display {
        height: 1;
        color: #94a3b8;
        margin-top: 1;
    }
    #progress {
        width: 100%;
        margin: 1 0 0 0;
    }
    #eta-display {
        height: 1;
        color: #94a3b8;
        text-style: italic;
    }
    #output-log {
        height: 1fr;
        border: solid #1e293b;
        background: #0d1526;
        margin-top: 1;
        padding: 0 1;
    }

    /* ── 底部按钮栏 ── */
    #button-bar {
        dock: bottom;
        /* 高度 4: 给按钮标签行留出空间,
           避免按钮文字被底部 Footer 遮住只剩色块 */
        height: 4;
        align: center middle;
        background: #131c2e;
        border-top: solid #1e293b;
    }
    #button-bar > Button {
        margin: 0 1;
        min-width: 20;
        text-style: bold;
    }
    #refresh {
        background: #f59e0b;
        color: #3b2000;
    }
    #refresh:hover {
        background: #fbbf24;
    }
    #save-config {
        background: #8b5cf6;
        color: #1e0a3c;
    }
    #save-config:hover {
        background: #a78bfa;
    }
    #save-config-bottom {
        background: #8b5cf6;
        color: #1e0a3c;
    }
    #save-config-bottom:hover {
        background: #a78bfa;
    }
    #quit {
        background: #ef4444;
        color: #3b0a0a;
    }
    #quit:hover {
        background: #f87171;
    }
    """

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
    _families: dict[str, str] = {}          # family -> checkpoint basename
    _preset: str = "sd"                     # 当前 forge_preset
    _defaults: dict[str, Any] = {}          # 来自 options 的 anima 默认值
    _poll_task: asyncio.Task | None = None
    _gen_task: asyncio.Task | None = None

    # ── 组件引用 ──
    output_log: RichLog
    progress_bar: ProgressBar
    eta_display: Static
    status_display: Static
    lora_container: Vertical
    lora_info: Static
    gen_btn: Button
    refresh_btn: Button

    # ═══════════════════════════════════════════════════════
    # 布局
    # ═══════════════════════════════════════════════════════

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Horizontal(id="main-layout"):
            # ────── 左: 参数面板 ──────
            with ScrollableContainer(id="param-panel"):
                # ── 主参数组: 模型选择 + 提示词 + 生成参数 (合并为一个分组) ──
                with Vertical(id="t2i-group"):
                    # ① 模型选择: 三个选择器一行排列
                    yield Label("模型选择 (Checkpoint / Text Encoder / VAE)", classes="sec-label")
                    with Horizontal(classes="model-row"):
                        with Vertical(classes="model-cell"):
                            yield Label("主模型", classes="param-label")
                            yield Select([("", "加载中...")], id="checkpoint", allow_blank=False)
                        with Vertical(classes="model-cell"):
                            yield Label("Text Encoder", classes="param-label")
                            yield Select([("", "不使用 / 默认")], id="text-encoder", allow_blank=False)
                        with Vertical(classes="model-cell"):
                            yield Label("VAE", classes="param-label")
                            yield Select([("", "自动 / 无")], id="vae", allow_blank=False)
                    with Horizontal(classes="model-row"):
                        with Vertical(classes="model-cell"):
                            yield Label("CLIP skip (跳过末层)", classes="param-label")
                            yield Input("2", id="clip-skip", type="integer")

                    # ② 正向提示词 (默认 6 行)
                    yield Label("正向提示词 (Prompt)", classes="sec-label")
                    yield TextArea(DEFAULT_PROMPT, id="prompt")

                    # ③ 负面提示词 (默认 3 行)
                    yield Label("负面提示词 (Negative Prompt)", classes="sec-label")
                    yield TextArea(DEFAULT_NEG_PROMPT, id="neg-prompt")

                    # ④ 生成参数 (采样设置 + 高清修复, 默认全部显示)
                    yield Label("生成参数", classes="sec-label")
                    with Horizontal():
                        sampler_opts = [(s, s) for s in self._samplers]
                        yield Select(sampler_opts, prompt="采样器 (Sampler)", id="sampler", value="ER SDE", allow_blank=False)
                        sched_opts = [(s, s) for s in self._schedulers]
                        yield Select(sched_opts, prompt="Schedule Type (调度器)", id="scheduler", value="beta", allow_blank=False)
                    with Grid(classes="param-grid"):
                        yield from self._param_cell("步数 (Steps)", "32", "steps", "integer")
                        yield from self._param_cell("CFG 引导", "4.0", "cfg-scale", "number")
                        yield from self._param_cell("蒸馏 CFG (Anima)", "3.0", "dcfg-scale", "number")
                        yield from self._param_cell("Shift (sigma)", "1.0", "sigma-shift", "number")
                        yield from self._param_cell("种子 (Seed)", "-1", "seed", "integer")
                        yield from self._param_cell("分辨率预设", "", "resolution", "resolution")
                        yield from self._param_cell("Batch Count", "1", "n-iter", "integer")
                        yield from self._param_cell("Batch Size", "1", "batch-size", "integer")
                        yield from self._param_cell("宽度 (Width)", "1024", "width", "integer")
                        yield from self._param_cell("高度 (Height)", "1024", "height", "integer")

                    # ── 高清修复 (并入生成参数区) ──
                    yield Label("高清修复 (HR Fix)", classes="sec-label")
                    with Horizontal(classes="hr-row"):
                        yield Checkbox("启用高清修复", id="enable-hr")
                        yield Input("2.0", placeholder="放大倍数", id="hr-scale", type="number")
                    with Horizontal(classes="hr-row"):
                        hr_up_opt = [
                            ("Latent", "Latent"),
                            ("ESRGAN_4x", "ESRGAN_4x"),
                            ("R-ESRGAN 4x+", "R-ESRGAN 4x+"),
                        ]
                        yield Select(hr_up_opt, prompt="放大器", id="hr-upscaler", value="Latent", allow_blank=False)
                        yield Input("0.7", placeholder="降噪强度", id="denoising", type="number")

                # ── LoRA 选择 (可折叠, 折叠时也显示已选摘要) ──
                with Collapsible(
                    title="LoRA",
                    collapsed=False,
                    id="sect-lora",
                    collapsed_symbol="[+]",
                    expanded_symbol="[-]",
                ):
                    with Vertical(classes="contents-pad"):
                        yield Static("正在加载 LoRA 列表...", id="lora-info")
                        with Vertical(id="lora-container"):
                            pass  # 启动后动态填充
                # 折叠时也常驻显示已选择的 LoRA 和权重 (稍小/弱化字体)
                yield Static("", id="lora-summary")

                # ── ADetailer 插件 ──
                with Collapsible(
                    title="ADetailer 局部修复 (插件)",
                    collapsed=False,
                    id="sect-adetailer",
                    collapsed_symbol="[+]",
                    expanded_symbol="[-]",
                ):
                    with Vertical(classes="contents-pad"):
                        with Horizontal(classes="hr-row"):
                            yield Checkbox("自动修脸", id="ad-face-enable")
                            yield Select([("", "不使用 / 默认")], prompt="修脸模型", id="ad-face-model", allow_blank=False)
                        with Horizontal(classes="hr-row"):
                            yield Checkbox("自动修手", id="ad-hand-enable")
                            yield Select([("", "不使用 / 默认")], prompt="修手模型", id="ad-hand-model", allow_blank=False)

            # ────── 右: 输出面板 ──────
            with Vertical(id="output-panel"):
                yield Button("生成图片  (Ctrl+G)", id="generate")
                yield Static("等待连接...", id="status-display")

                yield Label("配置预设", classes="panel-title")
                yield Select([], prompt="选择配置...", id="config-select", allow_blank=True)
                with Horizontal(classes="config-row"):
                    yield Input("", placeholder="新配置名 (留空=覆盖当前)", id="config-name")
                    yield Button("保存", id="save-config")

                yield Rule()
                yield Label("生成进度", classes="panel-title")
                yield ProgressBar(id="progress", total=100, show_eta=False)
                yield Static("", id="eta-display")

                yield Label("输出日志", classes="panel-title")
                yield RichLog(id="output-log", highlight=True, markup=True, wrap=True)

        # ────── 底部按钮栏 ──────
        with Horizontal(id="button-bar"):
            yield Button("刷新模型 (Ctrl+R)", id="refresh")
            yield Button("保存配置 (Ctrl+S)", id="save-config-bottom")
            yield Button("退出 (Ctrl+Q)", id="quit", variant="error")

        yield Footer()

    def _param_cell(self, label: str, value: str, wid: str, ptype: str):
        """生成一个 标签+输入框 单元格。ptype='resolution' 时生成分辨率 Select"""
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
        """缓存组件引用、聚焦提示词、加载 API 数据"""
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
        self.output_log.write(f"  输出目录: {os.path.abspath(OUTPUT_DIR)}")
        self.output_log.write(f"  配置目录: {os.path.abspath(CONFIG_DIR)}")
        self.output_log.write("[dim]快捷键: Ctrl+G 生成 | Ctrl+R 刷新 | Ctrl+S 保存 | Ctrl+Q 退出[/]")
        self.output_log.write("---")

        # 让光标直接落在提示词框, 启动即可输入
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
        # 退出前记住本次运行参数, 下次启动自动恢复
        self._save_last_config()

    def watch_generating(self, value: bool) -> None:
        self.gen_btn.disabled = value
        self.gen_btn.label = "生成中..." if value else "生成图片  (Ctrl+G)"
        self.refresh_btn.disabled = value

    def watch_progress_pct(self, value: float) -> None:
        self.progress_bar.progress = value

    # ═══════════════════════════════════════════════════════
    # API 数据加载
    # ═══════════════════════════════════════════════════════

    @work(exclusive=True, group="api")
    async def load_api_data(self) -> None:
        """获取 checkpoints / text_encoder / vae / loras / samplers / schedulers / adetailer"""
        try:
            self.output_log.write("[dim]正在加载模型数据...[/]")
            self.lora_info.update("正在加载 LoRA 列表...")
            self.status_display.update("正在连接 API...")

            async with httpx.AsyncClient(base_url=SD_WEBUI_URL, timeout=20, trust_env=False) as client:
                for ep in ("/sdapi/v1/refresh-checkpoints", "/sdapi/v1/refresh-loras"):
                    try:
                        await client.post(ep)
                    except Exception:
                        pass

                opts, models, modules, loras, samplers, schedulers, ad = await asyncio.gather(
                    self._get_json(client, "/sdapi/v1/options", {}),
                    self._get_json(client, "/sdapi/v1/sd-models", []),
                    self._get_json(client, "/sdapi/v1/sd-modules", []),
                    self._get_json(client, "/sdapi/v1/loras", []),
                    self._get_json(client, "/sdapi/v1/samplers", []),
                    self._get_json(client, "/sdapi/v1/schedulers", []),
                    self._get_json(client, "/adetailer/v1/ad_model", {}),
                )

            self._checkpoints = models or []
            self._loras = loras or []
            self._defaults = opts or {}

            if samplers:
                self._samplers = [s.get("name") for s in samplers if s.get("name")]
            if schedulers:
                self._schedulers = [s.get("name") for s in schedulers if s.get("name")]

            ad_models = ad.get("ad_model", []) if isinstance(ad, dict) else []
            self._ad_models = [m for m in ad_models if isinstance(m, str) and m]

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
                f"已连接 | {n_ckpt} 模型 | {n_te} 编码器 | {n_vae} VAE | {n_lora} LoRA"
            )
            self.output_log.write(
                f"[green]OK[/] 加载完成: {n_ckpt} 模型, {n_te} 编码器, {n_vae} VAE, "
                f"{n_lora} LoRA, {len(self._samplers)} 采样器, {len(self._ad_models)} ADetailer 模型"
            )

            # 优先恢复上次运行参数, 否则回落到默认配置
            if not self._restore_last_config():
                self._refresh_config_select(select=DEFAULT_CONFIG)

            self.output_log.write("---")
            self.output_log.write("[dim]参数已就绪, 点击「生成图片」或按 Ctrl+G[/]")
        except Exception as e:
            self.output_log.write(f"[red]API 数据加载失败: {e}[/]")
            self.status_display.update("API 加载失败, 请检查服务是否启动")
        finally:
            self.refresh_btn.disabled = False

    async def _get_json(self, client: httpx.AsyncClient, path: str, default: Any) -> Any:
        try:
            resp = await client.get(path, timeout=12)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return default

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
        # ── Checkpoint ──
        ckpt_select = self.query_one("#checkpoint", Select)
        ckpt_opts = []
        for m in self._checkpoints:
            fname = os.path.basename(str(m.get("filename", "")))
            ckpt_opts.append((fname, fname))
        if ckpt_opts:
            ckpt_select.set_options(ckpt_opts)
        else:
            ckpt_select.set_options([("", "无可用模型")])
        current_model = str(opts.get("sd_model_checkpoint", "") or "")
        try:
            ckpt_select.value = current_model
        except Exception:
            if ckpt_opts:
                ckpt_select.value = ckpt_opts[0][0]
        ckpt_select.prompt = "主模型 Checkpoint"

        # ── Text Encoder ──
        te_select = self.query_one("#text-encoder", Select)
        te_opts = [("", "不使用 / 默认")] + [
            (os.path.basename(str(m.get("filename", ""))), m.get("model_name", "?"))
            for m in self._text_encoders
        ]
        te_select.set_options(te_opts)
        te_default = self._module_basename(opts.get("forge_additional_modules", []), "text_encoder")
        try:
            te_select.value = te_default
        except Exception:
            te_select.value = ""
        te_select.prompt = "Text Encoder"

        # ── VAE ──
        vae_select = self.query_one("#vae", Select)
        vae_opts = [("", "自动 / 无")] + [
            (os.path.basename(str(m.get("filename", ""))), m.get("model_name", "?"))
            for m in self._vaes
        ]
        vae_select.set_options(vae_opts)
        vae_default = self._module_basename(opts.get("forge_additional_modules", []), "vae")
        try:
            vae_select.value = vae_default
        except Exception:
            vae_select.value = ""
        vae_select.prompt = "VAE"

        # ── CLIP skip ──
        clip_skip = opts.get("CLIP_stop_at_last_layers", 2)
        try:
            self.query_one("#clip-skip", Input).value = str(int(float(clip_skip)))
        except (ValueError, TypeError):
            self.query_one("#clip-skip", Input).value = "2"

    @staticmethod
    def _module_basename(modules: Any, kind: str) -> str:
        if not isinstance(modules, list):
            return ""
        for p in modules:
            p_str = str(p)
            low = p_str.lower()
            if kind == "text_encoder" and ("text_encoder" in low):
                return os.path.basename(p_str)
            if kind == "vae" and ("\\vae\\" in low or "/vae/" in low):
                return os.path.basename(p_str)
        return ""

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
        sampler_sel = self.query_one("#sampler", Select)
        sampler_sel.set_options([(s, s) for s in self._samplers])
        sched_sel = self.query_one("#scheduler", Select)
        sched_sel.set_options([(s, s) for s in self._schedulers])

    async def _populate_adetailer_selects(self) -> None:
        face_models = [m for m in self._ad_models if "face" in m.lower() or "landmark" in m.lower()]
        hand_models = [m for m in self._ad_models if "hand" in m.lower()]
        if not face_models:
            face_models = list(self._ad_models)
        if not hand_models:
            hand_models = list(self._ad_models)

        face_sel = self.query_one("#ad-face-model", Select)
        face_sel.set_options([("", "不使用 / 默认")] + [(m, m) for m in face_models])
        try:
            face_sel.value = AD_FACE_DEFAULT if AD_FACE_DEFAULT in face_models else (
                face_models[0] if face_models else ""
            )
        except Exception:
            face_sel.value = ""
        face_sel.prompt = "修脸模型"

        hand_sel = self.query_one("#ad-hand-model", Select)
        hand_sel.set_options([("", "不使用 / 默认")] + [(m, m) for m in hand_models])
        try:
            hand_sel.value = AD_HAND_DEFAULT if AD_HAND_DEFAULT in hand_models else (
                hand_models[0] if hand_models else ""
            )
        except Exception:
            hand_sel.value = ""
        hand_sel.prompt = "修手模型"

    async def _populate_loras(self, lora_list: list[dict[str, Any]]) -> None:
        await self.lora_container.remove_children()
        if not lora_list:
            self.lora_info.update("未获取到 LoRA, 或 API 不支持")
            self._update_lora_summary()
            return
        self.lora_info.update(f"共 {len(lora_list)} 个 LoRA, 勾选启用并设置权重")
        for i, lora in enumerate(lora_list):
            name = lora.get("name", "")
            if not name:
                continue
            row = Horizontal(classes="lora-row")
            cb = Checkbox(name, id=f"lora-cb-{i}")
            wt = Input("1.0", placeholder="权重", id=f"lora-wt-{i}", type="number")
            await self.lora_container.mount(row)
            await row.mount(cb, wt)
        self._update_lora_summary()

    def _update_lora_summary(self) -> None:
        """更新 LoRA 已选摘要 (折叠时也常驻显示, 稍小/弱化字体)"""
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
        summary.update(f"已选 LoRA: {', '.join(parts)}")

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        cb = event.checkbox
        if cb.id and cb.id.startswith("lora-cb-"):
            self._update_lora_summary()

    def on_input_changed(self, event: Input.Changed) -> None:
        inp = event.input
        if inp.id and inp.id.startswith("lora-wt-"):
            self._update_lora_summary()

    # ═══════════════════════════════════════════════════════
    # 配置预设 (configs/*.json)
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
        set_select("#sampler", "sampler")
        set_select("#scheduler", "scheduler")
        set_select("#checkpoint", "checkpoint")
        set_select("#text-encoder", "text_encoder")
        set_select("#vae", "vae")
        set_select("#hr-upscaler", "hr_upscaler")

        try:
            self.query_one("#enable-hr", Checkbox).value = bool(cfg.get("enable_hr", False))
        except Exception:
            pass

        try:
            loras = cfg.get("loras", [])
            for row in self.lora_container.children:
                if not isinstance(row, Horizontal):
                    continue
                cb = row.query_one(Checkbox)
                wt = row.query_one(Input)
                name = str(cb.label)
                for lora_name, weight in loras:
                    if str(lora_name) == name:
                        cb.value = True
                        wt.value = str(weight)
                        break
        except Exception:
            pass

        # 程序化赋值不触发 Changed 事件, 手动刷新 LoRA 摘要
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
            "text_encoder": sv("#text-encoder"),
            "vae": sv("#vae"),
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
            self.output_log.write(f"[green]配置已保存: {path}[/]")
        except Exception as e:
            self.output_log.write(f"[red]保存配置失败: {e}[/]")

    # ═══════════════════════════════════════════════════════
    # 记住上次运行参数 (last_run.json)
    # ═══════════════════════════════════════════════════════

    def _save_last_config(self) -> None:
        """把当前界面上的全部参数写入 configs/last_run.json, 供下次启动恢复"""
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
        """启动时恢复上次运行参数; 文件不存在返回 False"""
        path = os.path.join(CONFIG_DIR, LAST_CONFIG)
        cfg = self._load_config_file(path)
        if not cfg:
            return False
        self._apply_config(cfg)
        self._refresh_config_select(select=LAST_CONFIG)
        self.output_log.write(f"[green]已恢复上次运行参数: {path}[/]")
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
                    self.output_log.write(f"[green]已加载配置: {val}[/]")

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

    def action_generate(self) -> None:
        self._gen_task = asyncio.create_task(self._run_generation())

    def action_refresh(self) -> None:
        self.refresh_btn.disabled = True
        self.load_api_data()

    def action_save_config(self) -> None:
        self._save_current_config()

    def action_quit(self) -> None:
        self.exit()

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
        self.eta_display.update("准备中...")
        self.output_log.write("[bold cyan]开始生成图片...[/]")
        self.output_log.write("---")

        try:
            async with httpx.AsyncClient(base_url=SD_WEBUI_URL, timeout=1200, trust_env=False) as client:
                self._poll_task = asyncio.create_task(self._poll_progress(client))
                try:
                    response = await client.post("/sdapi/v1/txt2img", json=payload)
                finally:
                    if self._poll_task:
                        self._poll_task.cancel()
                        self._poll_task = None

                if response.status_code != 200:
                    self.output_log.write(f"[red]请求失败: HTTP {response.status_code}[/]")
                    self.output_log.write(f"[red]{response.text[:500]}[/]")
                    self.eta_display.update("生成失败")
                    return

                result = response.json()
                await self._process_results(result, payload)

        except asyncio.CancelledError:
            self.output_log.write("[yellow]生成被取消[/]")
        except httpx.TimeoutException:
            self.output_log.write("[red]请求超时, 请检查尺寸/步数是否过大[/]")
        except httpx.ConnectError:
            self.output_log.write(f"[red]无法连接 {SD_WEBUI_URL}, 请确认 API 已启动[/]")
        except Exception as exc:
            self.output_log.write(f"[red]发生错误: {exc}[/]")
        finally:
            self.generating = False
            self.eta_display.update("")

    async def _check_api(self) -> bool:
        try:
            async with httpx.AsyncClient(base_url=SD_WEBUI_URL, timeout=5, trust_env=False) as c:
                r = await c.get("/sdapi/v1/sd-models")
                return r.status_code == 200
        except Exception:
            self.output_log.write(f"[red]无法连接 SD WebUI ({SD_WEBUI_URL})[/]")
            self.output_log.write("[yellow]请确认: 1) WebUI 已启动  2) 已添加 --api 参数[/]")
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

    def _ad_arg(self, model: str) -> dict[str, Any]:
        return {
            "ad_model": model,
            **AD_DEFAULTS,
        }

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
            te = self._select_str("#text-encoder")
            vae = self._select_str("#vae")

            hr_enabled = self.query_one("#enable-hr", Checkbox).value
            hr_scale = float(self.query_one("#hr-scale", Input).value) if hr_enabled else 2.0
            hr_upscaler = self._select_str("#hr-upscaler", "Latent")
            denoising = float(self.query_one("#denoising", Input).value)

            selected_loras = self._get_selected_loras()
        except (ValueError, TypeError) as e:
            self.output_log.write(f"[red]参数解析错误: {e}[/]")
            return None

        # ── 完整提示词 ──
        full_prompt = prompt
        for lora_name, lora_weight in selected_loras:
            full_prompt += f" <lora:{lora_name}:{lora_weight}>"

        # ── ForgeUI Neo: forge_additional_modules (text_encoder + vae) ──
        preset = self._detect_preset(ckpt) if ckpt else self._preset
        BUILTIN_TE_PRESETS = {"sd", "xl"}
        additional_modules: list[str] = []
        if preset not in BUILTIN_TE_PRESETS:
            te_path = self._basename_to_path(self._text_encoders, te)
            if te_path:
                additional_modules.append(te_path)
        vae_path = self._basename_to_path(self._vaes, vae)
        if vae_path:
            additional_modules.append(vae_path)

        override_settings: dict[str, Any] = {
            "CLIP_stop_at_last_layers": clip_skip,
        }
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

        # ── ADetailer 局部修复 ──
        ad_args: list[dict[str, Any]] = []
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
            payload["alwayson_scripts"] = {"ADetailer": {"args": ad_args}}

        # ── 日志 ──
        self.output_log.write(f"[dim]提示词: {full_prompt[:100]}{'...' if len(full_prompt) > 100 else ''}[/]")
        self.output_log.write(
            f"[dim]Steps={steps} CFG={cfg} DCFG={dcfg} Shift={sigma_shift} "
            f"{width}x{height} Seed={seed} Batch={n_iter}x{batch}[/]"
        )
        self.output_log.write(f"[dim]采样器={sampler} Schedule={scheduler} 预设={preset}[/]")
        if ckpt:
            self.output_log.write(f"[dim]模型: {ckpt}  TE: {te or '默认'}  VAE: {vae or '自动'}[/]")
        if additional_modules:
            self.output_log.write(f"[dim]附加模块: {', '.join(os.path.basename(p) for p in additional_modules)}[/]")
        if selected_loras:
            self.output_log.write(f"[dim]LoRA: {', '.join(f'{n}@{w}' for n, w in selected_loras)}[/]")
        if hr_enabled:
            self.output_log.write(f"[dim]HR Fix: {hr_scale}x {hr_upscaler} denoise={denoising}[/]")
        if ad_args:
            self.output_log.write(
                f"[dim]ADetailer: {', '.join(a['ad_model'] for a in ad_args)} "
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
        result: list[tuple[str, float]] = []
        for child in self.lora_container.children:
            if not isinstance(child, Horizontal):
                continue
            cb = child.query_one(Checkbox)
            if cb.value:
                name = str(cb.label)
                wt_inp = child.query_one(Input)
                try:
                    weight = float(wt_inp.value)
                except (ValueError, TypeError):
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
                        self.eta_display.update(
                            f"进度 {pct:.0f}% | 步骤 {step}/{total} | 预计剩余 {eta:.0f}s"
                        )
                    else:
                        self.eta_display.update(f"进度 {pct:.0f}% | 步骤 {step}/{total}")
                else:
                    self.eta_display.update(f"进度 {pct:.0f}%")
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

        self.output_log.write("[bold green]生成完成[/]")
        self.output_log.write(f"  种子: {seed_used}")
        self.output_log.write(f"  模型: {model_name}")
        self.output_log.write(f"  采样器: {sampler_used}")
        self.output_log.write(f"  数量: {len(images)}")

        for i, img_b64 in enumerate(images):
            try:
                image = Image.open(BytesIO(base64.b64decode(img_b64)))
                filename = f"{timestamp}_seed{seed_used}_{i + 1}.png"
                filepath = os.path.join(OUTPUT_DIR, filename)
                image.save(filepath)
                self.output_log.write(f"  [green]图片 {i + 1}: {filepath}[/]")

                info_path = filepath.replace(".png", "_params.json")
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
                self.output_log.write(f"[red]保存图片 {i + 1} 失败: {e}[/]")

        self.output_log.write(f"[green]已保存到: {os.path.abspath(OUTPUT_DIR)}[/]")

        # 生成成功后记住本次参数, 下次启动自动恢复
        self._save_last_config()


# ════════════════════════════════════════════════════════════
# 入口
# ════════════════════════════════════════════════════════════

def main() -> None:
    T2IApp().run()


if __name__ == "__main__":
    main()
