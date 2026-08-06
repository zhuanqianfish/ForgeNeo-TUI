#!/usr/bin/env python
"""
ForgeUI Neo TUI — 主程序
========================
双 Tab 界面: 文生图 (t2i) / 图生图 (i2i)

本文件承载共享基础设施:
  * 国际化 (i18n): 默认中文, 非中文环境自动英文, 可用 .env 的 LANG 覆盖
  * .env 启动配置 (LANG / SD_WEBUI_URL / OUTPUT_DIR)
  * SD WebUI API 客户端
  * 图片预览 (ANSI 半块渲染) 与点击全屏查看
  * 文件选择器 (GUI 原生对话框优先, 否则 TUI 内部选择)
  * 剪贴板 (Windows) / 安全驱动 (VS Code 终端兼容)

用法:
    python TUI.py
"""

from __future__ import annotations

import asyncio
import base64
import ctypes
import json
import os
import sys
from datetime import datetime
from io import BytesIO
from typing import Any, Optional

import httpx
from PIL import Image
from rich.color import Color
from rich.style import Style
from rich.text import Text as RichText

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, ScrollableContainer, Vertical, VerticalScroll
from textual.reactive import reactive
from textual.screen import Screen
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
    TabbedContent,
    TabPane,
    TextArea,
)

# ════════════════════════════════════════════════════════════
# .env 启动配置
# ════════════════════════════════════════════════════════════


def _load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, _, v = line.partition("=")
                        env[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return env


ENV = _load_env()

# ════════════════════════════════════════════════════════════
# 配置
# ════════════════════════════════════════════════════════════

SD_WEBUI_URL = ENV.get("SD_WEBUI_URL", "http://127.0.0.1:7860").rstrip("/")
API_BASE = f"{SD_WEBUI_URL}/sdapi/v1"
OUTPUT_DIR = ENV.get("OUTPUT_DIR", "outputs")
CONFIG_DIR = "configs"
DEFAULT_CONFIG = "t2i_config.json"
# 记住上次运行参数: 退出/生成后写入, 下次启动时自动恢复
LAST_CONFIG = "last_run.json"
I2I_LAST_CONFIG = "i2i_last_run.json"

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
# 国际化 (i18n)
# ════════════════════════════════════════════════════════════


def _system_ui_lang() -> str | None:
    """Windows: 读取系统 UI 语言的主语言 ID (0x04=中文). 失败返回 None."""
    try:
        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return "zh" if langid == 0x04 else "en"
    except Exception:
        return None


def _detect_lang() -> str:
    """确定界面语言.

    优先级: .env 的 LANG > Windows 系统 UI 语言 > 非 Windows 的 LANG 环境变量
            > locale 区域名称 > 默认中文.
    默认中文, 仅在明确检测到系统为中文之外的语言时才切英文.
    """
    # 1. .env 显式配置 (用户明确选择)
    if ENV.get("LANG"):
        return "zh" if ENV["LANG"].lower().startswith("zh") else "en"
    # 2. Windows 系统 UI 语言 (最可靠; 避免被误导性的 LANG 环境变量干扰)
    sys_lang = _system_ui_lang()
    if sys_lang:
        return sys_lang
    # 3. 非 Windows: 参考 LANG 环境变量 (Linux/macOS 上可靠)
    if sys.platform != "win32":
        env_lang = (os.environ.get("LANG") or os.environ.get("LANGUAGE") or "").lower()
        if env_lang and not env_lang.startswith(("c", "posix")):
            return "zh" if env_lang.startswith("zh") else "en"
    # 4. locale 区域名称 (兼容 zh / Chinese 两种写法)
    try:
        import locale

        loc = (locale.getlocale(locale.LC_CTYPE)[0] or "").lower()
    except Exception:
        loc = ""
    if loc.startswith("zh") or loc.startswith("chinese"):
        return "zh"
    if loc.startswith(
        ("en", "ja", "ko", "de", "fr", "ru", "es", "pt", "it", "nl", "pl", "tr",
         "ar", "hi", "th", "vi", "id", "sv", "da", "fi", "cs", "hu", "uk")
    ):
        return "en"
    # 5. 区域未明确设置 → 默认中文 (应用为中文优先)
    return "zh"


LANG = _detect_lang()

# 中文 -> English 对照表 (仅英文环境生效; 未收录的中文串保持中文)
EN_TABLE: dict[str, str] = {
    # ── 主程序 / 标签页 ──
    "文生图": "Text-to-Image",
    "图生图": "Image-to-Image",
    "关闭": "Close",
    "退出 (Ctrl+Q)": "Quit (Ctrl+Q)",
    # ── 文生图: 模型 ──
    "模型选择 (Checkpoint / Text Encoder / VAE)": "Model (Checkpoint / Text Encoder / VAE)",
    "主模型": "Checkpoint",
    "Text Encoder": "Text Encoder",
    "VAE": "VAE",
    "CLIP skip (跳过末层)": "CLIP skip",
    # ── 提示词 ──
    "正向提示词 (Prompt)": "Positive Prompt",
    "负面提示词 (Negative Prompt)": "Negative Prompt",
    "正向提示词": "Positive Prompt",
    "反向提示词": "Negative Prompt",
    # ── 生成参数 ──
    "生成参数": "Generation Settings",
    "采样器 (Sampler)": "Sampler",
    "采样器": "Sampler",
    "Schedule Type (调度器)": "Schedule Type",
    "步数 (Steps)": "Steps",
    "步数": "Steps",
    "CFG 引导": "CFG",
    "CFG": "CFG",
    "蒸馏 CFG (Anima)": "Distilled CFG (Anima)",
    "Shift (sigma)": "Shift (sigma)",
    "种子 (Seed)": "Seed",
    "种子": "Seed",
    "分辨率预设": "Resolution",
    "Batch Count": "Batch Count",
    "Batch Size": "Batch Size",
    "宽度 (Width)": "Width",
    "高度 (Height)": "Height",
    "自定义": "Custom",
    "高清修复 (HR Fix)": "HR Fix",
    "启用高清修复": "Enable HR Fix",
    "放大倍数": "Upscale Factor",
    "放大器": "Upscaler",
    "降噪强度": "Denoising",
    # ── 图生图 ──
    "重绘幅度": "Denoising Strength",
    "随机种子": "Random Seed",
    "清空": "Clear",
    "选择图片": "Select Image",
    "输入图像": "Input Image",
    "蒙版预览": "Mask Preview",
    "蒙版模式": "Mask Mode",
    "整张图片": "Whole Image",
    "输出图像预览": "Output Preview",
    "输出预览": "Preview",
    "耗时": "Elapsed",
    # ── LoRA / ADetailer ──
    "LoRA": "LoRA",
    "正在加载 LoRA 列表...": "Loading LoRA list...",
    "未获取到 LoRA, 或 API 不支持": "No LoRA available (API may not support it)",
    "已选 LoRA": "Selected LoRA",
    "ADetailer 局部修复 (插件)": "ADetailer (Plugin)",
    "自动修脸": "Auto Face",
    "修脸模型": "Face Model",
    "自动修手": "Auto Hands",
    "修手模型": "Hand Model",
    # ── 右侧面板 / 按钮 ──
    "生成图片  (Ctrl+G)": "Generate  (Ctrl+G)",
    "生成中...": "Generating...",
    "等待连接...": "Connecting...",
    "配置预设": "Presets",
    "选择配置...": "Select preset...",
    "新配置名 (留空=覆盖当前)": "New preset name (blank = overwrite)",
    "保存": "Save",
    "生成进度": "Progress",
    "输出日志": "Log",
    "刷新模型 (Ctrl+R)": "Refresh Models (Ctrl+R)",
    "保存配置 (Ctrl+S)": "Save Config (Ctrl+S)",
    "生成": "Generate",
    # ── 状态 / 日志 ──
    "已连接": "Connected",
    "API 加载失败, 请检查服务是否启动": "API load failed. Check the service is running",
    "正在连接 API...": "Connecting to API...",
    "正在加载模型数据...": "Loading model data...",
    "生成完成": "Generation complete",
    "生成被取消": "Generation cancelled",
    "生成失败": "Generation failed",
    "请求超时, 请检查尺寸/步数是否过大": "Request timed out. Check size/steps",
    "开始生成图片...": "Generating image...",
    "准备中...": "Preparing...",
    "参数解析错误": "Parameter parse error",
    "无法连接 SD WebUI": "Cannot connect to SD WebUI",
    "已保存到": "Saved to",
    "点击放大查看": "Click to enlarge",
    "无预览": "No preview",
    "已恢复上次运行参数": "Restored last-run parameters",
    "已加载配置": "Loaded preset",
    "配置已保存": "Preset saved",
    "保存配置失败": "Failed to save preset",
    "保存图片失败": "Failed to save image",
    "图片": "Image",
    "种子": "Seed",
    "模型": "Model",
    "数量": "Count",
    "模型选择": "Model",
    "选择输入图片": "Select input image",
    "所有文件": "All files",
    "请求失败": "Request failed",
    "发生错误": "Error",
    "请确认 API 已启动": "make sure the API is running",
    "预设": "preset",
    "提示词": "Prompt",
    "附加模块": "Additional modules",
    "输出目录": "Output directory",
    "配置目录": "Config directory",
    "参数已就绪, 点击「生成图片」或按 Ctrl+G": "Ready. Press Ctrl+G or click Generate",
    "参数已就绪": "Ready",
    "无可用模型": "No models available",
    "不使用 / 默认": "None / Default",
    "自动 / 无": "Auto / None",
    "加载中...": "Loading...",
    "无法读取图片": "Cannot read image",
    "已载入输入图": "Input image loaded",
    "已清空输入图": "Input image cleared",
    "请先选择输入图片": "Please select an input image first",
    "无法连接": "Cannot connect",
    "未选择文件 (可在无 GUI 环境手动改代码或使用 fspicker)": "No file selected",
    "已连接 | {} 模型 | {} 编码器 | {} VAE | {} LoRA": "Connected | {} models | {} encoders | {} VAE | {} LoRA",
    "加载完成: {} 模型, {} 编码器, {} VAE, {} LoRA, {} 采样器, {} ADetailer 模型": "Loaded: {} models, {} encoders, {} VAEs, {} LoRAs, {} samplers, {} ADetailer models",
    "加载完成: {} 模型, {} VAE, {} 采样器": "Loaded: {} models, {} VAEs, {} samplers",
    "共 {} 个 LoRA, 勾选启用并设置权重": "{} LoRAs loaded. Check to enable and set weight",
    "进度 {}% | 步骤 {}/{} | 预计剩余 {}s": "Progress {}% | Step {}/{} | ETA {}s",
    "进度 {}% | 步骤 {}/{}": "Progress {}% | Step {}/{}",
    "进度 {}%": "Progress {}%",
    "耗时:{}s ｜ 种子:{}": "Elapsed: {}s | Seed: {}",
}


def tr(zh: str) -> str:
    """按当前语言返回文本; 中文直接返回原串, 英文查表, 未收录则回落中文."""
    if LANG == "zh":
        return zh
    return EN_TABLE.get(zh, zh)


def trf(fmt: str, *args: Any, **kw: Any) -> str:
    """翻译后格式化: trf("已连接 | {} 模型", 5)"""
    return tr(fmt).format(*args, **kw)


# ════════════════════════════════════════════════════════
# 系统剪贴板 (Windows) — 让 Ctrl+C / Ctrl+V 与系统剪贴板互通
#
# Textual 自带的 App.clipboard 只是应用内的一块内存, 文档明确说明
# 它不读取系统剪贴板。这里用 ctypes 调用 Win32 API 读写系统剪贴板。
#
# 重要: 必须为这些 API 显式声明 argtypes/restype。ctypes.windll 默认
# 把返回值当作 32 位 int, 而 HGLOBAL/HANDLE 是 64 位指针; 若句柄落在
# 4GB 以上, 返回值会被截断, 后续写入非法地址会触发原生层
# "基于堆栈的缓冲区溢出" (0xC0000409)。
# ════════════════════════════════════════════════════════
CF_UNICODETEXT = 13                      # CF_UNICODETEXT 剪贴板格式
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040


def _init_clipboard_apis() -> None:
    """为 Win32 剪贴板 API 声明参数/返回值类型 (避免 64 位指针截断)."""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    user32.IsClipboardFormatAvailable.restype = ctypes.c_int
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p


try:
    _init_clipboard_apis()
except Exception:
    pass


def _os_clipboard_get() -> str:
    """读取系统剪贴板文本 (Windows). 失败返回空字符串."""
    try:
        user32 = ctypes.windll.user32
        if not user32.OpenClipboard(None):
            return ""
        try:
            if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return ""
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            return ctypes.c_wchar_p(handle).value or ""
        finally:
            user32.CloseClipboard()
    except Exception:
        return ""


def _os_clipboard_set(text: str) -> bool:
    """写入系统剪贴板文本 (Windows). 成功返回 True."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            data = (text + "\x00").encode("utf-16-le")
            h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
            if not h_mem:
                return False
            ptr = kernel32.GlobalLock(h_mem)
            if not ptr:
                kernel32.GlobalFree(h_mem)
                return False
            ctypes.memmove(ptr, data, len(data))
            kernel32.GlobalUnlock(h_mem)
            if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
                kernel32.GlobalFree(h_mem)
                return False
            return True
        finally:
            user32.CloseClipboard()
    except Exception:
        return False


class _ClipboardMixin:
    """让 App 读写系统剪贴板, 使 Ctrl+C / Ctrl+V 与系统剪贴板互通."""

    @property
    def clipboard(self) -> str:
        text = _os_clipboard_get()
        return text if text else self._clipboard

    def copy_to_clipboard(self, text: str) -> None:
        self._clipboard = text
        _os_clipboard_set(text)


# ════════════════════════════════════════════════════════════
# Windows 驱动兼容层
#
# 部分终端 (尤其是 VS Code 集成终端, 基于 ConPTY / xterm.js)
# 对 Textual 启动时发送的 Kitty 键盘协议序列 "\x1b[>1u" 支持不完整,
# 在极端情况下可能引发原生层崩溃 (0xC0000409)。
# 仅在检测到 VS Code 终端时使用跳过该序列的安全驱动。
# ════════════════════════════════════════════════════════════

_SafeWindowsDriver: Any = None


def _build_safe_windows_driver():
    """构造一个跳过 Kitty 键盘协议序列的 Windows 驱动类."""
    global _SafeWindowsDriver
    if _SafeWindowsDriver is not None:
        return _SafeWindowsDriver

    from textual.drivers import win32
    from textual.drivers._writer_thread import WriterThread
    from textual.drivers.windows_driver import WindowsDriver

    class _SafeWindowsDriverClass(WindowsDriver):
        """Windows 驱动: 不发送 "\x1b[>1u" (Kitty 键盘协议)."""

        def start_application_mode(self) -> None:
            loop = asyncio.get_running_loop()
            self._restore_console = win32.enable_application_mode()
            self._writer_thread = WriterThread(self._file)
            self._writer_thread.start()
            self.write("\x1b[?1049h")  # Enable alt screen
            self._enable_mouse_support()
            self.write("\x1b[?25l")  # Hide cursor
            self.write("\033[?1004h")  # Enable FocusIn/FocusOut.
            # 注意: 此处不发送 "\x1b[>1u" (Kitty 键盘协议)
            self.flush()
            self._enable_bracketed_paste()
            self._event_thread = win32.EventMonitor(
                loop, self._app, self.exit_event, self.process_message
            )
            self._event_thread.start()

    _SafeWindowsDriver = _SafeWindowsDriverClass
    return _SafeWindowsDriverClass


def _pick_driver_class():
    """在 VS Code 集成终端中使用安全驱动, 其它终端自动选择."""
    if os.environ.get("TERM_PROGRAM") == "vscode" or os.environ.get("VSCODE_CWD"):
        try:
            return _build_safe_windows_driver()
        except Exception:
            return None
    return None


# ════════════════════════════════════════════════════════════
# SD WebUI API 客户端
# ════════════════════════════════════════════════════════════


class SDClient:
    """轻量异步客户端: 每次用 with 打开, 自动携带 trust_env=False 绕过代理."""

    def __init__(self, base_url: str = SD_WEBUI_URL, timeout: float = 30.0):
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, trust_env=False)

    async def __aenter__(self) -> "SDClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._client.aclose()

    @property
    def http(self) -> httpx.AsyncClient:
        return self._client

    async def get_json(self, path: str, default: Any) -> Any:
        try:
            resp = await self._client.get(path, timeout=12)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass
        return default


# ════════════════════════════════════════════════════════════
# 图片渲染 / 预览 / 全屏
# ════════════════════════════════════════════════════════════


def image_to_ansi(img: Image.Image, max_width: int = 58, max_height: int = 28) -> "RichText":
    """把 PIL 图片转换为半块字符艺术 (▀, 每字符 = 2 个纵向像素).

    返回 rich.text.Text, 每个字符带 24 位真彩色前景/背景样式,
    可直接放入 Static 正确渲染 (原始 ANSI 转义串不会被 Textual 解析).
    """
    try:
        img = img.convert("RGB")
        w, h = img.size
        scale = min(max_width / w, (max_height * 2) / h)
        scale = min(scale, 1.0)  # 只缩小, 不放大
        nw = max(1, int(w * scale))
        nh = max(1, int(h * scale))
        img = img.resize((nw, nh * 2), Image.LANCZOS)
        px = img.load()
        text = RichText()
        for y in range(0, nh * 2, 2):
            for x in range(nw):
                top = px[x, y]
                bottom = px[x, y + 1] if y + 1 < nh * 2 else (0, 0, 0)
                text.append(
                    "\u2580",
                    style=Style(
                        color=Color.from_rgb(top[0], top[1], top[2]),
                        bgcolor=Color.from_rgb(bottom[0], bottom[1], bottom[2]),
                    ),
                )
            text.append("\n")
        return text
    except Exception:
        return RichText("")


class ImagePreview(Static):
    """可点击的图片预览: 显示 ANSI 渲染图, 点击后全屏查看."""

    def __init__(self, placeholder: str = "", max_w: int = 58, max_h: int = 28, **kw: Any):
        super().__init__(placeholder or tr("无预览"), **kw)
        self._max_w = max_w
        self._max_h = max_h
        self._ansi: RichText | None = None
        self._title: str = tr("输出预览")

    def set_title(self, title: str) -> None:
        self._title = title

    def set_image(self, img: Image.Image | None) -> None:
        if img is None:
            self._ansi = None
            self.update(tr("无预览"))
            return
        self._ansi = image_to_ansi(img, self._max_w, self._max_h)
        self.update(self._ansi or tr("无预览"))
        self.tooltip = tr("点击放大查看")

    def on_click(self, event: Any) -> None:
        if self._ansi:
            self.app.push_screen(FullscreenImage(self._ansi, self._title))


class FullscreenImage(Screen):
    """全屏查看图片 (带关闭按钮 / Esc / q)."""

    BINDINGS = [
        Binding("escape", "close", "关闭"),
        Binding("q", "close", "关闭"),
    ]

    def __init__(self, ansi: "RichText", title: str = ""):
        super().__init__()
        self._ansi = ansi
        self._title = title

    def compose(self) -> ComposeResult:
        with Vertical(id="fs-container"):
            with Horizontal(id="fs-header"):
                yield Label(self._title, id="fs-title")
                yield Button(tr("关闭 ✕"), id="fs-close", variant="error")
            yield Static(self._ansi, id="fs-image")

    def action_close(self) -> None:
        self.dismiss()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "fs-close":
            self.action_close()


# ════════════════════════════════════════════════════════════
# 文件选择器: GUI 原生对话框优先, 否则 TUI 内部选择
# ════════════════════════════════════════════════════════════


def _gui_available() -> bool:
    """判断当前环境是否存在可用 GUI 窗口 (Windows 桌面会话)."""
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
        return True
    except Exception:
        return False


def pick_image_file_gui() -> Optional[str]:
    """调用系统原生 OpenFileDialog 选择图片 (Windows). 取消返回 None."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            path = filedialog.askopenfilename(
                title=tr("选择输入图片"),
                filetypes=[
                    (tr("图片"), "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
                    (tr("所有文件"), "*.*"),
                ],
            )
        finally:
            root.destroy()
        return path if path else None
    except Exception:
        return None


def pick_image_file() -> Optional[str]:
    """选择图片文件: GUI 原生对话框 > textual-fspicker > None (调用方让用户手输路径)."""
    if _gui_available():
        path = pick_image_file_gui()
        if path:
            return path
    try:
        from fspicker import FilePicker  # type: ignore

        return str(FilePicker)
    except Exception:
        return None


# ════════════════════════════════════════════════════════════
# 共享基础 CSS (App 层)
# ════════════════════════════════════════════════════════════

APP_CSS = """
Screen {
    background: #0b1220;
}

Header {
    background: #131c2e;
    color: #7dd3fc;
}

Footer {
    background: #131c2e;
    color: #94a3b8;
}

/* ── 基础控件 ── */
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
TextArea {
    border: solid #334155;
    background: #0d1526;
    padding: 0 1;
    color: #e2e8f0;
}
TextArea:focus {
    border: solid #22d3ee;
}
Checkbox {
    color: #e2e8f0;
}
Button {
    background: #1e293b;
    color: #e2e8f0;
    border: round #334155;
}
Button:hover {
    background: #334155;
}
Button:disabled {
    background: #1e293b;
    color: #64748b;
}
ProgressBar {
    color: #22d3ee;
    background: #1e293b;
}
RichLog {
    color: #cbd5e1;
}
ScrollableContainer {
    scrollbar-size: 1 1;
    scrollbar-color: #22d3ee #0f172a;
}
.sec-label {
    color: #7dd3fc;
    text-style: bold;
    margin-top: 1;
}
.panel-title {
    color: #94a3b8;
    text-style: bold;
    margin-top: 1;
}
.param-label {
    color: #94a3b8;
    margin-top: 1;
}

/* ── 标签页 ── */
TabbedContent {
    height: 1fr;
}
TabbedContent > Horizontal > TabPane {
    height: 1fr;
    padding: 0 1;
}

/* ── 图片预览 / 全屏 ── */
ImagePreview {
    border: solid #1e293b;
    background: #0d1526;
    padding: 1;
    content-align: center middle;
}
ImagePreview:hover {
    border: solid #22d3ee;
}
#fs-container {
    width: 100%;
    height: 100%;
    background: #0b1220 95%;
}
#fs-header {
    height: 3;
    align: left middle;
    padding: 0 1;
}
#fs-title {
    width: 1fr;
    color: #e2e8f0;
    text-style: bold;
}
#fs-close {
    width: 16;
}
#fs-image {
    width: 100%;
    height: 1fr;
    overflow-y: auto;
    overflow-x: hidden;
    padding: 1;
    content-align: center top;
}
"""


# ════════════════════════════════════════════════════════════
# 主程序 (双 Tab)
# ════════════════════════════════════════════════════════════


class TUIApp(_ClipboardMixin, App[None]):
    """ForgeUI Neo TUI: 文生图 + 图生图"""

    TITLE = "ForgeUI Neo TUI - ForgeUI"
    SUB_TITLE = "Text-to-Image / Image-to-Image"

    BINDINGS = [
        Binding("ctrl+q", "quit", "退出", priority=True),
        Binding("ctrl+p", "command_palette", "命令面板"),
    ]

    CSS = APP_CSS

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # 延迟导入避免循环依赖, 并把文生图/图生图的面板样式合并进全局样式
        if self.CSS == APP_CSS:
            from i2i import I2I_CSS
            from t2i import T2I_CSS

            type(self).CSS = APP_CSS + T2I_CSS + I2I_CSS
        super().__init__(*args, **kwargs)

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with TabbedContent(initial="tab-t2i"):
            with TabPane(tr("文生图"), id="tab-t2i"):
                yield from self._compose_t2i()
            with TabPane(tr("图生图"), id="tab-i2i"):
                yield from self._compose_i2i()
        yield Footer()

    def _compose_t2i(self) -> ComposeResult:
        # 延迟导入避免循环依赖
        from t2i import T2IPane

        yield T2IPane(id="t2i-pane")

    def _compose_i2i(self) -> ComposeResult:
        from i2i import I2IPane

        yield I2IPane(id="i2i-pane")


def main() -> None:
    TUIApp(driver_class=_pick_driver_class()).run()


if __name__ == "__main__":
    main()
