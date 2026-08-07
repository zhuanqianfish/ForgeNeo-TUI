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

# PyInstaller 打包后: EXE 所在目录用于读写 (.env / configs / outputs)
# 开发模式: 脚本所在目录
if getattr(sys, "frozen", False):
    ROOT_DIR = os.path.dirname(sys.executable)
else:
    ROOT_DIR = os.path.dirname(os.path.abspath(__file__))

# PyInstaller 打包资源的临时解压目录 (用于读取打包的字体等资源)
_BUNDLE_DIR = getattr(sys, "_MEIPASS", ROOT_DIR)


def _load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    try:
        path = os.path.join(ROOT_DIR, ".env")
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
OUTPUT_FORMAT = ENV.get("OUTPUT_FORMAT", "png").lower().lstrip(".")
# PIL save() 需要的格式名称映射 (jpg→JPEG, jpeg→JPEG, 其余大写即可)
_FORMAT_MAP: dict[str, str] = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "gif": "GIF",
    "bmp": "BMP",
}
PIL_FORMAT = _FORMAT_MAP.get(OUTPUT_FORMAT, OUTPUT_FORMAT.upper())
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
    "ad_steps": 20,
    "ad_cfg_scale": 4.0,
    "ad_denoising_strength": 0.35,
    "ad_inpaint_only_masked": True,
    "ad_inpaint_only_masked_padding": 32,
}
AD_FACE_DEFAULT = "face_yolov8n.pt"
AD_HAND_DEFAULT = "hand_yolov8n.pt"

# ════════════════════════════════════════════════════════════
# Nerd Font 图标常量 (需要终端安装 Nerd Font 才能正确显示)
# 下载字体: python download_font.py jetbrains
# ════════════════════════════════════════════════════════════

# 图标使用 Nerd Font 字符码点 (nf-xxx 系列)
# 如果终端不支持 Nerd Font, 这些字符可能显示为方框/空白
class NF:
    """Nerd Font 图标常量 (FontAwesome / Devicons / Octicons 集合)."""
    # 文件夹 / 文件
    FOLDER = "\uf07b"        # 
    FOLDER_OPEN = "\uf07c"   # 
    FILE = "\uf15b"          # 
    IMAGE = "\uf1c5"         # 
    # 操作
    CLOSE = "\uf00d"         #  (times)
    CHECK = "\uf00c"         #  (check)
    REFRESH = "\uf021"       #  (refresh)
    SAVE = "\uf0c7"          #  (save/floppy)
    GENERATE = "\uf0e7"      #  (lightning)
    QUIT = "\uf08b"          #  (sign-out)
    SETTINGS = "\uf013"      #  (gear/cog)
    # 状态
    LINK = "\uf0c1"          #  (link/connected)
    UNLINK = "\uf127"        #  (chain-broken/disconnected)
    CLOCK = "\uf017"         #  (clock)
    SPINNER = "\uf110"       #  (spinner)
    INFO = "\uf05a"          #  (info-circle)
    WARNING = "\uf071"       #  (warning)
    ERROR = "\uf057"         #  (times-circle)
    SUCCESS = "\uf058"       #  (check-circle)
    # 模型 / AI
    AI = "\uf544"            #  (brain)
    MAGIC = "\uf0d0"         #  (magic)
    PAINT_BRUSH = "\uf1fc"   #  (paint-brush)
    PHOTO = "\uf03e"         #  (photo)
    # 标签页
    TAB = "\uf0ca"           #  (list)
    # 其他
    SEARCH = "\uf002"        #  (search)
    EDIT = "\uf044"          #  (edit)
    TRASH = "\uf1f8"         #  (trash)
    EYE = "\uf06e"           #  (eye)
    DOWNLOAD = "\uf019"      #  (download)
    UPLOAD = "\uf093"        #  (upload)
    COG = "\uf085"           #  (cogs)
    SLIDERS = "\uf1de"       #  (sliders)
    LAYER = "\uf064"         #  (layers)
    CODE = "\uf121"          #  (code)
    TERMINAL = "\uf120"      #  (terminal)
    CHART = "\uf080"         #  (bar-chart)
    DATABASE = "\uf1c0"      #  (database)
    SERVER = "\uf233"        #  (server)
    MICROCHIP = "\uf2db"     #  (microchip)
    BOLT = "\uf0e7"          #  (bolt)
    FIRE = "\uf06d"          #  (fire)
    STAR = "\uf005"          #  (star)
    HEART = "\uf004"         #  (heart)
    HOME = "\uf015"          #  (home)
    LIST = "\uf03a"          #  (list)
    TH = "\uf00a"            #  (th)
    CUBES = "\uf1b3"         #  (cubes)
    PUZZLE = "\uf12e"        #  (puzzle-piece)
    WRENCH = "\uf0ad"        #  (wrench)
    LOCK = "\uf023"          #  (lock)
    UNLOCK = "\uf09c"        #  (unlock)
    KEY = "\uf084"           #  (key)
    TAG = "\uf02b"           #  (tag)
    BOOKMARK = "\uf02e"      #  (bookmark)
    FLAG = "\uf024"          #  (flag)
    CIRCLE = "\uf111"        #  (circle)
    CIRCLE_O = "\uf10c"      #  (circle-o)
    DOT = "\uf192"           #  (dot-circle-o)
    PLUS = "\uf067"          #  (plus)
    MINUS = "\uf068"         #  (minus)
    ARROW_RIGHT = "\uf061"   #  (arrow-right)
    ARROW_LEFT = "\uf060"    #  (arrow-left)
    ARROW_UP = "\uf062"      #  (arrow-up)
    ARROW_DOWN = "\uf063"    #  (arrow-down)
    CHEVRON_DOWN = "\uf078"  #  (chevron-down)
    CHEVRON_UP = "\uf077"    #  (chevron-up)
    CHEVRON_RIGHT = "\uf054" #  (chevron-right)
    CHEVRON_LEFT = "\uf053"  #  (chevron-left)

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
    # ── 图生图模式 ──
    "图生图模式": "Image Mode",
    "缩放模式": "Resize Mode",
    "重绘幅度 (Denoising Strength)": "Denoising Strength",
    # ── Never OOM Integrated ──
    "Never OOM Integrated": "Never OOM Integrated",
    "Enabled for UNet (always offload)": "Enabled for UNet (always offload)",
    "Enabled for VAE (always tiled)": "Enabled for VAE (always tiled)",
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
    """构造一个跳过 Kitty 键盘协议序列的 Windows 驱动类.

    同时增强对终端窗口大小调整事件的容错处理，避免因控制台缓冲区
    操作引发 0xC0000409 栈缓冲区溢出崩溃。
    """
    global _SafeWindowsDriver
    if _SafeWindowsDriver is not None:
        return _SafeWindowsDriver

    import threading
    from textual.drivers import win32
    from textual.drivers._writer_thread import WriterThread
    from textual.drivers.windows_driver import WindowsDriver
    from textual.events import Resize
    from textual.geometry import Size
    from asyncio import run_coroutine_threadsafe

    class _SafeEventMonitor(win32.EventMonitor):
        """增强的事件监控线程: 对 resize 事件添加防抖和容错."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._last_size: tuple[int, int] | None = None
            self._resize_lock = threading.Lock()

        def on_size_change(self, width: int, height: int) -> None:
            """重写: 对 resize 事件添加防抖和尺寸校验."""
            try:
                # 过滤无效尺寸 (0 或负数)
                if width <= 0 or height <= 0:
                    return
                # 防抖: 忽略与上次相同的尺寸
                with self._resize_lock:
                    if self._last_size == (width, height):
                        return
                    self._last_size = (width, height)
                # 发送 Resize 事件
                size = Size(width, height)
                event = Resize(size, size)
                run_coroutine_threadsafe(
                    self.app._post_message(event), loop=self.loop
                )
            except Exception:
                pass

    class _SafeWindowsDriverClass(WindowsDriver):
        """Windows 驱动: 不发送 "\x1b[>1u" (Kitty 键盘协议), 增强 resize 容错."""

        def start_application_mode(self) -> None:
            loop = asyncio.get_running_loop()
            try:
                self._restore_console = win32.enable_application_mode()
            except Exception:
                self._restore_console = None
            self._writer_thread = WriterThread(self._file)
            self._writer_thread.start()
            try:
                self.write("\x1b[?1049h")  # Enable alt screen
                self._enable_mouse_support()
                self.write("\x1b[?25l")  # Hide cursor
                self.write("\033[?1004h")  # Enable FocusIn/FocusOut.
                # 注意: 此处不发送 "\x1b[>1u" (Kitty 键盘协议)
                self.flush()
                self._enable_bracketed_paste()
            except Exception:
                pass
            # 使用增强的 EventMonitor
            self._event_thread = _SafeEventMonitor(
                loop, self._app, self.exit_event, self.process_message
            )
            self._event_thread.start()

        def process_message(self, message: tuple) -> None:
            """处理控制台消息，对 resize 事件添加容错."""
            try:
                super().process_message(message)
            except Exception:
                pass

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


def _resize_console_window():
    """调整控制台窗口大小为屏幕的 80% 并居中显示 (仅 Windows 原生控制台)."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        # 获取屏幕分辨率
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        # 计算窗口大小 (80%)
        win_w = int(screen_w * 0.8)
        win_h = int(screen_h * 0.8)
        # 计算居中位置
        win_x = (screen_w - win_w) // 2
        win_y = (screen_h - win_h) // 2
        # 获取控制台窗口句柄
        hwnd = kernel32.GetConsoleWindow()
        if not hwnd:
            return
        # SWP_NOZORDER=0x0004 保持 Z 顺序不变
        user32.SetWindowPos(hwnd, 0, win_x, win_y, win_w, win_h, 0x0004)
    except Exception:
        pass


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
#
# 使用 textual-image 库实现高清图片渲染:
#   * KittyRenderer  → kitty 协议, 原生像素级 (最优)
#   * SixelRenderer  → sixel 协议, 兼容更多终端
#   * BlockRenderer  → 字符方块, 所有终端兼容 (画质较低)
# textual-image 会自动检测终端能力并选择最佳后端。
# ════════════════════════════════════════════════════════════

# 尝试导入 textual-image; 失败时回退到 ANSI 半块渲染
# 注意: textual_image.widget 在导入时会调用 get_cell_size() 查询终端像素尺寸,
# 在不支持该转义序列的终端 (如 Windows Terminal) 上会超时报错 (无害但输出干扰信息)。
# 解决方案: 在导入 widget 前预缓存 get_cell_size 结果, 跳过终端查询。
try:
    from textual_image._terminal import get_cell_size as _get_cell_size
    from textual_image._terminal import CellSize as _CellSize
    # 预设缓存: VT340 默认值 (10x20 像素), 避免终端转义序列查询超时
    _get_cell_size._result = _CellSize(10, 20)
    from textual_image.widget import Image as TImageWidget
    _HAS_TEXTUAL_IMAGE = True
except Exception:
    _HAS_TEXTUAL_IMAGE = False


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


class ImagePreview(Vertical):
    """可点击的图片预览: 使用 textual-image 高清渲染, 点击后全屏查看.

    当 textual-image 不可用时回退到 ANSI 半块渲染。
    """

    def __init__(self, placeholder: str = "", max_w: int = 58, max_h: int = 28, **kw: Any):
        super().__init__(**kw)
        self._max_w = max_w
        self._max_h = max_h
        self._image: Image.Image | None = None
        self._ansi: RichText | None = None
        self._title: str = tr("输出预览")
        self._placeholder_text = placeholder or tr("无预览")
        self._content: Any = None  # 当前显示的子 widget

    def set_title(self, title: str) -> None:
        self._title = title

    def _clear_content(self) -> None:
        """移除当前内容 widget."""
        if self._content is not None:
            try:
                self._content.remove()
            except Exception:
                pass
            self._content = None

    def set_image(self, img: Image.Image | None) -> None:
        if img is None:
            self._image = None
            self._ansi = None
            self._clear_content()
            self._content = Static(self._placeholder_text, classes="preview-placeholder")
            self.mount(self._content)
            return

        self._image = img
        self._clear_content()

        if _HAS_TEXTUAL_IMAGE:
            # 使用 textual-image 高清渲染 (自动选择 Kitty/Sixel/Block)
            try:
                self._content = TImageWidget(image=img, classes="preview-image")
                self.mount(self._content)
                self.tooltip = tr("点击放大查看")
                return
            except Exception:
                pass

        # 回退: ANSI 半块渲染
        self._ansi = image_to_ansi(img, self._max_w, self._max_h)
        self._content = Static(self._ansi or self._placeholder_text, classes="preview-image")
        self.mount(self._content)
        self.tooltip = tr("点击放大查看")

    def on_click(self, event: Any) -> None:
        # 有图片时打开全屏查看
        if self._image is not None:
            self.app.push_screen(FullscreenImage(self._image, self._title))
        elif self._ansi is not None:
            self.app.push_screen(FullscreenImage(self._ansi, self._title))


class FullscreenImage(Screen):
    """全屏查看图片 (带关闭按钮 / Esc / q).

    支持两种模式:
      * 传入 PIL.Image → 使用 textual-image 高清渲染
      * 传入 RichText  → 使用 ANSI 半块渲染 (回退)
    """

    BINDINGS = [
        Binding("escape", "close", "关闭"),
        Binding("q", "close", "关闭"),
    ]

    def __init__(self, image: "Image.Image | RichText", title: str = ""):
        super().__init__()
        self._image = image
        self._title = title

    def compose(self) -> ComposeResult:
        with Vertical(id="fs-container"):
            with Horizontal(id="fs-header"):
                yield Label(self._title, id="fs-title")
                yield Button(f"{tr('关闭')} {NF.CLOSE}", id="fs-close", variant="error")
            if isinstance(self._image, Image.Image) and _HAS_TEXTUAL_IMAGE:
                yield TImageWidget(image=self._image, id="fs-image")
            else:
                yield Static(self._image, id="fs-image")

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
# 启动 Logo (ASCII 艺术字) — "MoYu ForgeNeo-TUI"
# ════════════════════════════════════════════════════════════

_LOGO_ART: dict[str, list[str]] = {
    "M": ["███╗   ███╗", "████╗ ████║", "██╔████╔██║", "██║╚██╔╝██║", "██║ ╚═╝ ██║", "╚═╝     ╚═╝"],
    "o": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "Y": ["██╗   ██╗", "╚██╗ ██╔╝", " ╚████╔╝ ", "  ╚██╔╝  ", "   ██║   ", "   ╚═╝   "],
    "u": ["██╗   ██╗", "██║   ██║", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "F": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "██║     ", "╚═╝     "],
    "r": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔══██╗", "██║  ██║", "╚═╝  ╚═╝"],
    "g": [" ██████╗ ", "██╔════╝ ", "██║  ███╗", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "e": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "███████╗", "╚══════╝"],
    "N": ["███╗   ██╗", "████╗  ██║", "██╔██╗ ██║", "██║╚██╗██║", "██║ ╚████║", "╚═╝  ╚═══╝"],
    "T": ["████████╗", "╚══██╔══╝", "   ██║   ", "   ██║   ", "   ██║   ", "   ╚═╝   "],
    "I": ["██╗", "██║", "██║", "██║", "██║", "╚═╝"],
    "-": ["     ", " ███ ", " ═══ ", "     ", "     ", "     "],
    "U": ["██╗   ██╗", "██║   ██║", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    " ": ["     ", "     ", "     ", "     ", "     ", "     "],
}


def render_logo_word(word: str) -> list[str]:
    """把单词渲染成 6 行 ASCII 艺术字 (统一填充至最大宽度 12 确保列对齐)."""
    arts = [_LOGO_ART.get(c, _LOGO_ART[" "]) for c in word]
    # 将所有字符统一填充到最大宽度 12，避免因宽度不同导致列错位
    padded_arts = [[line.ljust(12) for line in ch] for ch in arts]
    lines: list[str] = []
    for i in range(6):
        lines.append(" ".join(ch[i] for ch in padded_arts).rstrip())
    return lines


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    try:
        h = hex_color.lstrip("#")
        return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (34, 211, 238)


def _lerp(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def build_logo_text(colors: list[str] | None = None) -> "RichText":
    """构建带垂直渐变色的 Logo 文本 (MoYu 和 ForgeNeo-TUI 分两行显示)."""
    colors = colors or ["#22d3ee", "#a78bfa", "#f472b6"]
    rgb = [_hex_to_rgb(c) for c in colors] or [(34, 211, 238)]
    lines1 = render_logo_word("MoYu")
    lines2 = render_logo_word("ForgeNeo-TUI")
    lines = lines1 + [""] + lines2  # 中间加一个空行分隔
    text = RichText()
    n = len(lines)
    for idx, line in enumerate(lines):
        # 在颜色列表中插值 (按行渐变)
        t = idx / max(1, n - 1) * (len(rgb) - 1)
        i0 = int(t)
        i1 = min(i0 + 1, len(rgb) - 1)
        c = _lerp(rgb[i0], rgb[i1], t - i0)
        text.append(line + "\n", style=Style(color=Color.from_rgb(*c)))
    return text


# ════════════════════════════════════════════════════════════
# 风格配置文件 (configs/style.json) + .env 覆盖
# 可配置: 字体名 / 颜色 / 界面缩放等级 / 启动画面 / 半透明背景图
# ════════════════════════════════════════════════════════════

_STYLE_CACHE: dict | None = None


def _style_from_env(key: str) -> str | None:
    """读取配置: os.environ 优先 (便于测试覆盖), 其次 .env 文件."""
    if key in os.environ:
        return os.environ.get(key)
    return ENV.get(key)


def get_style_config() -> dict:
    """读取风格配置 (style.json + .env + 环境变量), 结果缓存."""
    global _STYLE_CACHE
    if _STYLE_CACHE is not None:
        return _STYLE_CACHE
    cfg: dict = {
        "logo": {"enabled": True, "colors": ["#22d3ee", "#a78bfa", "#f472b6"]},
        "splash": {"enabled": True, "seconds": 2.5},
        "font": {"name": "", "file": ""},
        "ui": {
            "scale": 1.0,
            "accent": "#22d3ee",
            "background": "#0b1220",
            "panel": "#0f1626",
            "alpha": 60,
            "text": "#e2e8f0",
        },
        "background_image": {"path": "", "dim": 0.25},
    }
    # 1. 读取 style.json: STYLE_CONFIG 指定 > configs/style.json > ./style.json (第一个存在的生效)
    candidates: list[str] = []
    env_style = _style_from_env("STYLE_CONFIG")
    if env_style:
        candidates.append(env_style)
    candidates.extend([os.path.join("configs", "style.json"), os.path.join(".", "style.json")])
    for style_path in candidates:
        try:
            p = os.path.join(ROOT_DIR, style_path)
            if not os.path.exists(p):
                p2 = os.path.join(_BUNDLE_DIR, style_path)
                if os.path.exists(p2):
                    p = p2
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            for sec, d in data.items():
                if sec in cfg and isinstance(d, dict):
                    cfg[sec].update({k: v for k, v in d.items() if v is not None})
            break
        except Exception:
            continue

    # 2. .env / 环境变量覆盖
    def _flag(key: str, sec: str, field: str, default: bool) -> None:
        v = _style_from_env(key)
        if v is not None:
            cfg[sec][field] = v.lower() not in ("0", "false", "no", "off")

    def _num(key: str, sec: str, field: str) -> None:
        v = _style_from_env(key)
        if v is not None:
            try:
                cfg[sec][field] = float(v)
            except ValueError:
                pass

    _flag("SPLASH_ENABLED", "splash", "enabled", True)
    _num("SPLASH_SECONDS", "splash", "seconds")
    _flag("LOGO_ENABLED", "logo", "enabled", True)
    v = _style_from_env("LOGO_COLORS")
    if v:
        cfg["logo"]["colors"] = [c.strip() for c in v.split(",") if c.strip()]
    v = _style_from_env("FONT_NAME")
    if v is not None:
        cfg["font"]["name"] = v
    v = _style_from_env("FONT_FILE")
    if v is not None:
        cfg["font"]["file"] = v
    _num("UI_SCALE", "ui", "scale")
    v = _style_from_env("ACCENT_COLOR")
    if v:
        cfg["ui"]["accent"] = v
    v = _style_from_env("BACKGROUND_COLOR")
    if v:
        cfg["ui"]["background"] = v
    v = _style_from_env("PANEL_COLOR")
    if v:
        cfg["ui"]["panel"] = v
    _num("PANEL_ALPHA", "ui", "alpha")
    v = _style_from_env("TEXT_COLOR")
    if v:
        cfg["ui"]["text"] = v
    v = _style_from_env("BACKGROUND_IMAGE")
    if v is not None:
        cfg["background_image"]["path"] = v
    _num("BACKGROUND_DIM", "background_image", "dim")
    _STYLE_CACHE = cfg
    return cfg


def compute_css_variables() -> dict[str, str]:
    """根据风格配置生成 Textual CSS 变量 (颜色 + 缩放后的尺寸)."""
    cfg = get_style_config()
    ui = cfg["ui"]
    scale = max(0.8, min(1.25, float(ui.get("scale", 1.0))))
    return {
        "accent": ui.get("accent", "#22d3ee"),
        "bg": ui.get("background", "#0b1220"),
        "panel": ui.get("panel", "#0f1626"),
        "alpha": f"{int(ui.get('alpha', 60))}%",
        "text": ui.get("text", "#e2e8f0"),
        # 界面缩放等级 -> 预计算尺寸
        "pad": str(max(0, int(1 * scale))),
        "pad2": str(max(0, int(2 * scale))),
        "prompt_h": str(max(2, int(8 * scale))),
        "neg_h": str(max(1, int(4 * scale))),
        "preview_h": str(max(4, int(12 * scale))),
        "i2i_preview_h": str(max(6, int(22 * scale))),
        "i2i_canvas_h": str(max(4, int(10 * scale))),
        "tabs_h": "1fr",
    }


def _font_family_from_file(path: str) -> str:
    """尽力从 TTF/OTF/TTC 字体文件中解析字体族名 (name 表, NameID=1)."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        if data[:4] == b"ttcf":  # TrueType Collection: 取第一个字体
            num_fonts = int.from_bytes(data[8:12], "big")
            if num_fonts < 1:
                raise ValueError("empty TTC")
            off = int.from_bytes(data[12:16], "big")
        else:
            off = 0
        num_tables = int.from_bytes(data[off + 4 : off + 6], "big")
        for i in range(num_tables):
            rec = off + 12 + i * 16
            tag = data[rec : rec + 4]
            t_off = int.from_bytes(data[rec + 8 : rec + 12], "big")
            if tag == b"name":
                return _parse_name_table(data, t_off)
        raise ValueError("no name table")
    except Exception:
        return os.path.splitext(os.path.basename(path))[0]


def _parse_name_table(data: bytes, off: int) -> str:
    count = int.from_bytes(data[off + 2 : off + 4], "big")
    str_off = off + int.from_bytes(data[off + 4 : off + 6], "big")
    best: tuple[int, str] | None = None
    for i in range(count):
        rec = off + 6 + i * 12
        platform = int.from_bytes(data[rec : rec + 2], "big")
        language = int.from_bytes(data[rec + 4 : rec + 6], "big")
        name_id = int.from_bytes(data[rec + 6 : rec + 8], "big")
        length = int.from_bytes(data[rec + 8 : rec + 10], "big")
        n_off = str_off + int.from_bytes(data[rec + 10 : rec + 12], "big")
        if name_id != 1:
            continue
        raw = data[n_off : n_off + length]
        fam = ""
        for codec in ("utf-16-be", "utf-8"):
            try:
                fam = raw.decode(codec).strip("\x00 ")
                break
            except Exception:
                continue
        if not fam:
            continue
        score = 3 if (platform == 3 and language == 0x409) else (2 if platform == 3 else 1)
        if best is None or score > best[0]:
            best = (score, fam)
    return best[1] if best else ""


def _install_font_file(path: str) -> str | None:
    """把字体文件安装到当前用户的字体目录并注册, 返回字体族名; 失败返回 None."""
    if not os.path.exists(path):
        return None
    family = _font_family_from_file(path)
    if not family:
        return None
    try:
        import shutil

        if sys.platform == "win32":
            fonts_dir = os.path.join(
                os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                "Microsoft", "Windows", "Fonts",
            )
            os.makedirs(fonts_dir, exist_ok=True)
            dest = os.path.join(fonts_dir, os.path.basename(path))
            if os.path.abspath(path).lower() != os.path.abspath(dest).lower():
                shutil.copy2(path, dest)
            import winreg  # type: ignore

            suffix = "(TrueType)" if os.path.splitext(path)[1].lower() == ".ttf" else "(OpenType)"
            with winreg.CreateKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows NT\CurrentVersion\Fonts",
            ) as key:
                winreg.SetValueEx(key, f"{family} {suffix}", 0, winreg.REG_SZ, dest)
        elif sys.platform == "darwin":
            fonts_dir = os.path.join(os.path.expanduser("~"), "Library", "Fonts")
            os.makedirs(fonts_dir, exist_ok=True)
            shutil.copy2(path, os.path.join(fonts_dir, os.path.basename(path)))
        else:  # Linux / BSD
            fonts_dir = os.path.join(os.path.expanduser("~"), ".local", "share", "fonts")
            os.makedirs(fonts_dir, exist_ok=True)
            shutil.copy2(path, os.path.join(fonts_dir, os.path.basename(path)))
            try:
                import subprocess

                subprocess.run(["fc-cache", "-f"], capture_output=True, timeout=30)
            except Exception:
                pass
        return family
    except Exception:
        return None


def _apply_terminal_font() -> None:
    """设置终端字体 (尽力而为).

    优先级: FONT_FILE (自定义字体文件, 自动安装到系统) > FONT_NAME.
    通过 OSC 50 转义序列切换字体, 仅支持该序列的终端生效
    (xterm/mintty/kitty 等; Windows Terminal 需在设置中手动配置字体).
    """
    cfg = get_style_config()["font"]
    name = str(cfg.get("name", "") or "")
    file_path = str(cfg.get("file", "") or "")
    if file_path:
        p = file_path if os.path.isabs(file_path) else os.path.join(ROOT_DIR, file_path)
        if not os.path.exists(p):
            # 打包模式: 尝试从 bundle 目录查找
            p2 = os.path.join(_BUNDLE_DIR, file_path)
            if os.path.exists(p2):
                p = p2
        fam = _install_font_file(p)
        if fam:
            name = fam
    if not name:
        return
    try:
        sys.stdout.write(f"\x1b]50;{name}\x07")
        sys.stdout.flush()
    except Exception:
        pass


# ════════════════════════════════════════════════════════════
# 启动画面 (Splash) + 半透明背景图
# ════════════════════════════════════════════════════════════


class SplashScreen(Screen):
    """启动 Logo 画面: 自动消失, 按任意键可跳过."""

    BINDINGS = [
        Binding("escape", "dismiss", "跳过"),
        Binding("q", "dismiss", "跳过"),
        Binding("space", "dismiss", "跳过"),
        Binding("enter", "dismiss", "跳过"),
    ]

    def __init__(self, seconds: float = 2.5):
        super().__init__()
        self._seconds = seconds

    def _auto_close(self) -> None:
        self.dismiss()  # 不返回 AwaitComplete, 避免被回调机制 await

    def on_mount(self) -> None:
        self.set_timer(self._seconds, self._auto_close)

    def on_click(self, event: Any) -> None:
        self.dismiss()

    def compose(self) -> ComposeResult:
        cfg = get_style_config()
        logo = build_logo_text(cfg["logo"].get("colors"))
        with Vertical(id="splash-container"):
            yield Static(logo, id="splash-logo")
            yield Label("ForgeUI Neo TUI  \u2014  " + trf("文生图 / 图生图"), id="splash-sub")
            yield Label(tr("按任意键继续 ..."), id="splash-hint")


def _render_bg(img: Image.Image, width: int, height: int, dim: float) -> "RichText":
    """把背景图缩放到终端尺寸并压暗, 生成半透明背景 Text."""
    try:
        img = img.convert("RGB")
        w, h = img.size
        nw = max(1, width)
        nh = max(1, height)
        scale = min(nw / w, (nh * 2) / h)
        scale = min(scale, 4.0)  # 允许适度放大铺满, 避免小图太小
        rw = max(1, int(w * scale))
        rh = max(1, int(h * scale))
        img = img.resize((rw, rh * 2), Image.LANCZOS)
        px = img.load()
        f = max(0.0, min(1.0, dim))
        text = RichText()
        for y in range(0, rh * 2, 2):
            for x in range(rw):
                top = px[x, y]
                bottom = px[x, y + 1] if y + 1 < rh * 2 else (0, 0, 0)
                text.append(
                    "\u2580",
                    style=Style(
                        color=Color.from_rgb(int(top[0] * f), int(top[1] * f), int(top[2] * f)),
                        bgcolor=Color.from_rgb(int(bottom[0] * f), int(bottom[1] * f), int(bottom[2] * f)),
                    ),
                )
            text.append("\n")
        return text
    except Exception:
        return RichText("")


class BackgroundImage(Static):
    """全屏半透明背景图: 作为 App 首个子节点渲染在最底层."""

    def __init__(self, **kw: Any):
        super().__init__("", **kw)
        self._dim = 0.25
        self._img: Image.Image | None = None
        cfg = get_style_config()["background_image"]
        try:
            self._dim = float(cfg.get("dim", 0.25))
        except (ValueError, TypeError):
            self._dim = 0.25
        path = cfg.get("path", "")
        if path:
            p = path if os.path.isabs(path) else os.path.join(ROOT_DIR, path)
            if not os.path.exists(p):
                p2 = os.path.join(_BUNDLE_DIR, path)
                if os.path.exists(p2):
                    p = p2
            try:
                self._img = Image.open(p).convert("RGB")
            except Exception:
                self._img = None

    def _redraw(self) -> None:
        if self._img is None:
            return
        try:
            size = self.screen.size
            self.update(_render_bg(self._img, size.width, size.height, self._dim))
        except Exception:
            pass

    def on_mount(self) -> None:
        self._redraw()

    def on_resize(self, event: Any) -> None:
        self._redraw()


# ════════════════════════════════════════════════════════════
# 共享基础 CSS (App 层)
# ════════════════════════════════════════════════════════════

APP_CSS = """
Screen {
    background: $bg;
}

/* ── 半透明背景图 (App 首个子节点, 渲染在最底层) ── */
#bg-image {
    width: 100%;
    height: 100%;
}

/* ── 启动画面 (Splash) ── */
#splash-container {
    width: 100%;
    height: 100%;
    align: center middle;
    background: $bg;
}
#splash-logo {
    width: auto;
    height: auto;
    text-align: center;
}
#splash-sub {
    color: $accent;
    text-style: bold;
    text-align: center;
    margin-top: 1;
}
#splash-hint {
    color: #64748b;
    text-align: center;
    margin-top: 1;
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
    color: $text;
}
Input:focus {
    border: tall $accent;
}
Select {
    margin-bottom: 1;
    background: #0d1526;
}
TextArea {
    border: solid #334155;
    background: #0d1526;
    padding: 0 1;
    color: $text;
}
TextArea:focus {
    border: solid $accent;
}
Checkbox {
    color: $text;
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
    color: $accent;
    background: #1e293b;
}
RichLog {
    color: $text;
}
ScrollableContainer {
    scrollbar-size: 1 1;
    scrollbar-color: $accent #0f172a;
}
.sec-label {
    color: $accent;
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
    overflow: hidden;
}
ImagePreview:hover {
    border: solid $accent;
}
ImagePreview .preview-placeholder {
    color: #64748b;
    text-align: center;
    width: 100%;
    height: 100%;
    content-align: center middle;
}
ImagePreview .preview-image {
    width: 100%;
    height: 100%;
}
#fs-container {
    width: 100%;
    height: 100%;
    background: $bg 95%;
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

            type(self).CSS = APP_CSS  + I2I_CSS + T2I_CSS
        super().__init__(*args, **kwargs)

    def get_css_variables(self) -> dict[str, str]:
        variables = super().get_css_variables()
        variables.update(compute_css_variables())
        return variables

    def on_mount(self) -> None:
        _apply_terminal_font()
        # 调整控制台窗口大小为屏幕 80% 并居中
        _resize_console_window()
        # 强制激活文生图标签页为默认 (延迟执行确保 DOM 已就绪)
        self.set_timer(0.1, self._activate_t2i_tab)
        cfg = get_style_config()
        if cfg["splash"].get("enabled", True) and cfg["logo"].get("enabled", True):
            try:
                self.call_after_refresh(
                    lambda: self.push_screen(SplashScreen(float(cfg["splash"].get("seconds", 2.5))))
                )
            except Exception:
                pass

    def _activate_t2i_tab(self) -> None:
        """强制激活文生图标签页."""
        try:
            tabs = self.query_one(TabbedContent)
            tabs.active = "tab-t2i"
        except Exception:
            pass

    def compose(self) -> ComposeResult:
        cfg = get_style_config()
        if cfg["background_image"].get("path"):
            yield BackgroundImage(id="bg-image")
        yield Header(show_clock=True)
        with TabbedContent(initial="tab-t2i"):
            with TabPane(tr("图生图"), id="tab-i2i"):
                yield from self._compose_i2i()
            with TabPane(tr("文生图"), id="tab-t2i"):
                yield from self._compose_t2i()    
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
