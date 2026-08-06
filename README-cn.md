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
- **图生图** — 输入图片、重绘幅度装饰条、蒙版预览、模型 / VAE 选择
- **输出图片预览** — 点击任意预览即可全屏查看，带关闭按钮（Esc / `q` / 按钮）
- **国际化（i18n）** — 默认中文；非中文系统自动英文；可通过 `.env` 覆盖
- **`.env` 启动配置** — 语言、WebUI 地址、输出目录
- **智能文件选择器** — 有 GUI 会话时调用系统原生 OpenFileDialog，否则回退 TUI 内部选择器
- **配置预设** — 界面内即可把参数保存 / 加载为 `configs/*.json` 命名预设
- **记忆上次运行参数** — 退出与生成后自动保存，下次启动自动恢复
- **实时进度** — 进度条、步骤计数与剩余时间估算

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
├── run.bat / run.ps1 / run.sh   # 启动脚本
├── requirements.txt             # Python 依赖
├── .env.example                 # 启动配置示例
├── configs/                     # 配置预设
└── outputs/                     # 生成图片 + 参数（已加入 .gitignore）
```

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
