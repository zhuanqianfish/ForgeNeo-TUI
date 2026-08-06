# ForgeUI Neo TUI — 文生图 / 图生图终端客户端

面向 **Forge WebUI / SD WebUI（A1111 兼容 API）** 的现代化终端（TUI）客户端，专为 **ForgeUI Neo** 模型栈（Anima / Qwen 等使用 `forge_additional_modules` 的模型家族）优化。

无需浏览器，在终端里即可编写提示词、选择模型、叠加 LoRA、调节采样参数，或对输入图片进行图生图处理。

---

## 功能特性

- **双模式标签页界面** — 文生图与图生图整合在一个应用内
- **终端内即可修改全部生成参数** — 无需改代码
- **模型选择** — Checkpoint / Text Encoder / VAE 并排一行
- **数据动态加载** — 启动时从 API 自动拉取模型、LoRA、采样器、调度器和 ADetailer 模型
- **多行提示词** — 正向 / 负面提示词编辑器（6 行 / 3 行）
- **LoRA 叠加** — 可勾选任意多个 LoRA 并单独设置权重；折叠时仍以弱化小字常驻显示已选摘要
- **LoRA 树形目录** — 按文件夹路径自动分级显示，支持展开/折叠，带滚动条
- **图生图** — 输入图片、重绘幅度装饰条、蒙版预览、模型 / VAE 选择
- **高清图片预览** — 使用 textual-image 库自动选择最佳渲染后端（Kitty/Sixel/Block），点击全屏查看
- **输出格式可配置** — 通过 `.env` 的 `OUTPUT_FORMAT` 支持 png/jpg/jpeg/webp/gif/bmp
- **Nerd Font 图标** — 界面使用 Nerd Font 图标，可一键下载到项目本地
- **国际化（i18n）** — 默认中文；非中文系统自动英文；可通过 `.env` 覆盖
- **`.env` 启动配置** — 语言、WebUI 地址、输出目录、输出格式
- **智能文件选择器** — 有 GUI 会话时调用系统原生 OpenFileDialog，否则回退 TUI 内部选择器
- **配置预设** — 界面内即可把参数保存 / 加载为 `configs/*.json` 命名预设
- **记忆上次运行参数** — 退出与生成后自动保存，下次启动自动恢复
- **实时进度** — 进度条、步骤计数与剩余时间估算
- **可打包为 EXE** — 使用 PyInstaller 一键打包为 Windows 可执行文件

---

## 环境要求

| 组件 | 最低版本 | 说明 |
|---|---|---|
| Python | 3.10+ | 已在 3.11 上测试 |
| textual | >= 8.2.0 | TUI 框架 |
| httpx | >= 0.24.0 | 异步 HTTP 客户端 |
| Pillow | >= 10.0.0 | 图片处理 |

需要运行中的 **Forge WebUI**（或任意 A1111 兼容后端），并且：

- 已启用 API（`--api` 参数）
- 已安装 **ADetailer** 扩展（可选，用于修脸 / 修手）

可选：`textual-fspicker` 作为 TUI 兜底文件选择器（仅无 GUI 会话时需要）。

---

## 安装

```bash
# 1.（推荐）创建并激活虚拟环境
python -m venv .venv
# Windows: .venv\Scripts\activate       Linux/macOS: source .venv/bin/activate

# 2. 安装依赖（启动脚本首次运行也会自动完成）
python install.py

# 3.（可选）复制 .env.example 为 .env 并按需修改
copy .env.example .env        # Windows
# cp .env.example .env        # Linux/macOS
```

> **首次启动依赖检测：** `install.py` 会检测 `requirements.txt` 中的依赖是否已正确安装，
> 缺失则自动安装。检测结果缓存在 `configs/.deps_checked`（以 requirements 指纹为键），
> **只检测一次**；如需强制重检，运行 `python install.py --force`。

### 启动脚本

| 脚本 | 平台 | 说明 |
|---|---|---|
| `run.bat` | Windows（cmd） | 先检测依赖（仅首次），再启动 `TUI.py` |
| `run.ps1` | Windows（PowerShell） | 先检测依赖（仅首次），再启动 `TUI.py` |
| `run.sh` | Linux / macOS | 先检测依赖（仅首次），再启动 `TUI.py`（先 `chmod +x run.sh`） |

---

## 后端配置

启动 Forge WebUI 并开启 API，使客户端可以通过 `http://127.0.0.1:7860` 访问：

```bash
# Windows（在 webui-user.bat 中设置 COMMANDLINE_ARGS 或启动参数）
set COMMANDLINE_ARGS=--api
```

客户端使用以下接口（均在 `http://127.0.0.1:7860` 下）：

- `/sdapi/v1/options`、`/sdapi/v1/sd-models`、`/sdapi/v1/sd-modules`、`/sdapi/v1/loras`
- `/sdapi/v1/samplers`、`/sdapi/v1/schedulers`、`/sdapi/v1/refresh-checkpoints`、`/sdapi/v1/refresh-loras`
- `/sdapi/v1/txt2img`、`/sdapi/v1/img2img`、`/sdapi/v1/progress`
- `/adetailer/v1/ad_model`（需安装 ADetailer 扩展）

> **注意：** 所有 HTTP 请求均使用 `trust_env=False`，本地请求不会经过系统代理。

---

## 快速开始

```bash
python TUI.py        # 主程序: 文生图 + 图生图 标签页
python t2i.py        # 独立运行文生图
python i2i.py        # 独立运行图生图

# 或直接用启动脚本（会自动完成首次依赖检测）:
#   Windows:  运行 run.bat（或 run.ps1）
#   Linux/macOS: ./run.sh
```

启动后客户端会自动连接 API、加载模型 / LoRA / 采样器、恢复上次运行参数，并将光标聚焦到提示词框。

输入提示词后按 **`Ctrl+G`** 生成。图片保存到 `outputs/` 目录，每张图带一份 `*_params.json` 记录所用参数。点击任意预览可全屏查看。

---

## 界面布局

```
┌─ 标签页: [文生图] [图生图] ─────────────────────────────────────────────┐
│ ╭─ 文生图标签 ──────────────────────╮  ╭─ 图生图标签 ─────────────────────╮ │
│ │ 模型选择 (Checkpoint/TE/VAE)      │  │ 正向 / 反向提示词                │ │
│ │ 正向 / 负面提示词                 │  │ 采样器 / 步数 / CFG / 种子       │ │
│ │ 生成参数 + 高清修复               │  │ 重绘幅度装饰条                   │ │
│ │ LoRA / ADetailer                  │  │ 模型 / VAE                       │ │
│ │ [输入图像] [蒙版预览]             │  │ [选图] [清空] [随机] [生成]      │ │
│ ╰──────────────────────────────────╯  │ 输出预览 + 日志                  │ │
│                                       ╰──────────────────────────────────╯ │
│ 输出预览（点击全屏+关闭）/ 进度 / 日志                                      │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 快捷键

| 快捷键 | 功能 |
|---|---|
| `Ctrl+G` | 生成（当前标签页） |
| `Ctrl+R` | 从 API 刷新模型数据 |
| `Ctrl+S` | 将当前参数保存为配置预设（文生图） |
| `Ctrl+P` | 调出命令面板 |
| `Ctrl+Q` | 退出（自动保存本次参数） |
| `Esc` / `q` / 关闭按钮 | 关闭全屏图片查看 |

底部状态栏会同步显示这些按键（`^g`、`^r`、`^s`、`^p`、`^q`）。

---

## 国际化

- **默认：中文**
- **自动切换：** 仅当明确检测到系统为中文之外的语言时才切英文
  （Windows 读取系统 UI 语言；其它平台参考 `LANG` 区域设置）
- **`.env` 覆盖：** 设置 `LANG=zh` 或 `LANG=en`（以 `zh` 开头 → 中文，其它 → 英文）

### `.env` 配置项

| 键 | 默认值 | 说明 |
|---|---|---|
| `LANG` | *自动* | `zh` 或 `en` |
| `SD_WEBUI_URL` | `http://127.0.0.1:7860` | WebUI API 地址 |
| `OUTPUT_DIR` | `outputs` | 输出目录 |
| `OUTPUT_FORMAT` | `png` | 输出图片格式（png/jpg/jpeg/webp/gif/bmp） |
| `STYLE_CONFIG` | `configs/style.json` | 风格配置文件路径 |
| `SPLASH_ENABLED` / `SPLASH_SECONDS` | `true` / `2.5` | 启动时显示 ASCII Logo 启动画面（任意键可跳过） |
| `LOGO_COLORS` / `LOGO_ENABLED` | 渐变 / `true` | 启动 Logo 渐变颜色 / 是否显示 |
| `FONT_NAME` | *空* | 终端字体名，通过 OSC 50 尽力设置（仅支持的终端生效） |
| `UI_SCALE` | `1.0` | 界面缩放等级（`0.8`~`1.25`，影响提示词框/预览/内边距等尺寸） |
| `ACCENT_COLOR` / `BACKGROUND_COLOR` | `#22d3ee` / `#0b1220` | 强调色 / 主背景色 |
| `PANEL_COLOR` / `PANEL_ALPHA` | `#0f1626` / `60` | 面板颜色 / 不透明度（%） |
| `TEXT_COLOR` | `#e2e8f0` | 文字颜色 |
| `BACKGROUND_IMAGE` | *空* | 可选半透明背景图路径（渲染在界面底层） |
| `BACKGROUND_DIM` | `0.25` | 背景图压暗系数（`0.05`~`1.0`，越小越暗，保证文字可读） |

### 主题与风格

界面的视觉风格可通过 JSON 风格文件或上述 `.env` 键配置：

- 复制 `style.example.json` 为 `configs/style.json` 后修改，可控制启动
  Logo / 启动画面、字体名、界面缩放等级、配色与背景图。
- 环境变量（`.env` 或系统）优先于 JSON 文件。
- **启动画面：** 启动时全宽显示渐变色 "MoYu ForgeNeo-TUI" ASCII 艺术字，
  停留 `SPLASH_SECONDS` 秒后自动消失（按任意键可跳过）。
- **半透明背景图：** 设置 `BACKGROUND_IMAGE` 为图片路径，按 `BACKGROUND_DIM`
  压暗后渲染在界面底层（半透明面板会透出背景图）。
- **字体：** `FONT_NAME` 通过 OSC 50 尽力设置，仅实现该转义序列的终端会生效。
- **界面缩放：** `UI_SCALE` 缩放提示词框、预览与内边距（终端字体本身无法由应用调整）。

### 加入自定义字体

两种方式：

**方式一：自定义字体文件（推荐）—— `FONT_FILE`**

把 `.ttf` / `.otf` / `.ttc` 字体文件放到任意位置，然后在 `.env` 中指定：

```bash
# .env
FONT_FILE=fonts/MyFont.ttf
```

或写入 `style.json`：

```json
{ "font": { "name": "", "file": "fonts/MyFont.ttf" } }
```

启动时应用会自动：

1. 从文件读取**字体族名**（TrueType `name` 表，`NameID=1`；解析失败则回退用文件名）；
2. **安装到当前用户的字体目录并注册**，无需管理员权限：
   - Windows：`%LOCALAPPDATA%\Microsoft\Windows\Fonts` + `HKCU` 字体注册表
   - Linux：`~/.local/share/fonts`（随后执行 `fc-cache -f`）
   - macOS：`~/Library/Fonts`
3. 通过 OSC 50 转义序列把终端字体切换为该字体（尽力而为）。

安装后该字体对**系统上所有程序**可用，你也可以在任何终端的字体设置里手动选择它。

**方式二：直接指定字体名 —— `FONT_NAME`**

```bash
FONT_NAME=JetBrains Mono
```

启动时发送 `ESC ] 50 ; <名称> BEL`。仅实现 OSC 50 的终端（xterm、mintty、kitty 等）会自动切换。

> **Windows Terminal 说明：** Windows Terminal **不支持** OSC 50 字体切换。用
> `FONT_FILE` 安装字体（或手动安装）后，在终端设置中选择该字体即可：
> `配置文件 → 默认值 → 外观 → 字体`（或编辑 `settings.json` 中的
> `"profiles.defaults.font.face"`）。

---

## 配置说明

所有预设都以 JSON 文件存放在 `configs/` 目录：

| 文件 | 用途 |
|---|---|
| `t2i_config.json` | 文生图默认预设 |
| `t2i_config_default.json` | 随仓库分发的基础默认配置 |
| `last_run.json` | 自动生成：文生图上次运行记忆 |
| `i2i_last_run.json` | 自动生成：图生图上次运行记忆 |
| `<名称>.json` | 通过「保存」按钮创建的命名预设 |

---

## 项目结构

```
摸鱼ForgeNeo-TUI/
├── TUI.py                       # 主程序: 标签页 + 共享基础设施
├── t2i.py                       # 文生图模块（面板 + 独立应用）
├── i2i.py                       # 图生图模块（面板 + 独立应用）
├── install.py                   # 依赖检测/安装（首次运行, 带缓存）
├── download_font.py             # Nerd Font 下载脚本
├── build.bat / build.spec       # PyInstaller 打包脚本/配置
├── run.bat / run.ps1 / run.sh   # 启动脚本
├── requirements.txt             # Python 依赖
├── .env.example                 # 启动配置示例
├── style.example.json           # 风格配置示例
├── configs/                     # 配置预设 + style.json
├── fonts/                       # Nerd Font 字体文件（下载后存放）
└── outputs/                     # 生成图片 + 参数（已加入 .gitignore）
```

---

## Nerd Font 字体与图标

本项目使用 Nerd Font 图标改善界面显示。推荐下载 Nerd Font 到项目本地：

```bash
# 下载 JetBrains Mono Nerd Font（推荐）
python download_font.py jetbrains

# 或选择其他字体
python download_font.py --list    # 查看可用字体
python download_font.py cascadia  # CaskaydiaCove (Windows Terminal 风格)
python download_font.py fira      # FiraCode
python download_font.py hack      # Hack
```

下载后，在 `.env` 中设置：

```bash
FONT_FILE=fonts/JetBrainsMonoNerdFont-Regular.ttf
```

启动时会自动安装字体到系统并尝试通过 OSC 50 切换终端字体。
Windows Terminal 需在设置中手动选择该字体：`配置文件 → 默认值 → 外观 → 字体`。

---

## 打包为 Windows EXE

使用 PyInstaller 将项目打包为单个 EXE 文件：

```bash
# 方法一：使用构建脚本（推荐）
build.bat

# 方法二：手动执行
pip install pyinstaller
pyinstaller build.spec --noconfirm
```

打包完成后，EXE 文件位于 `dist/ForgeUI-Neo-TUI.exe`。

**使用方法：**
1. 将 `ForgeUI-Neo-TUI.exe` 复制到任意目录
2. 在同目录创建 `.env` 文件（从 `.env.example` 复制并修改）
3. 运行 `ForgeUI-Neo-TUI.exe`

> **注意：** EXE 所在目录用于读写 `.env`、`configs/`、`outputs/` 等文件。
> 打包的字体和配置文件会自动从 EXE 内部读取。

---

## 常见问题

### 提示「API 加载失败」/ 状态栏显示连接失败

1. 确认 Forge WebUI 已启动并带 `--api` 参数
2. 检查地址（`.env` 或 `TUI.py` 中的 `SD_WEBUI_URL`，默认 `http://127.0.0.1:7860`）
3. 本客户端刻意绕过系统代理访问 localhost（`trust_env=False`）

### 模型列表为空

- 按 `Ctrl+R` 重新拉取模型 / LoRA
- 查看 Forge WebUI 日志中 `/sdapi/v1/refresh-*` 是否有报错

### 启动时崩溃「基于堆栈的缓冲区溢出」（VS Code 终端）

- 应用会自动检测 VS Code 集成终端（ConPTY），并禁用可能引发原生层崩溃的 Kitty 键盘协议序列。其它终端不受影响。

### 文件选择器打不开

- 需要 GUI 桌面会话才能使用原生对话框；无 GUI 环境可安装 `textual-fspicker` 作为 TUI 兜底。

---

## License

本项目按现状提供，许可详情请咨询仓库所有者。


## 支持本项目
本项目为完全免费开源项目，利用个人业余时间维护开发。
如果项目对你有帮助，小额赞助可以补贴服务器开销，助力项目持续迭代。
**赞助完全自愿**，给项目点 Star ⭐，也是对开发者莫大的鼓励。

[![ko‑fi](https://img.shields.io/badge/Ko‑fi‑Support‑ff5e5b?logo=ko‑fi)](https://ko‑fi.com/zqfish)