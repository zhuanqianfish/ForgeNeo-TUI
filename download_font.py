#!/usr/bin/env python
"""
Nerd Font 下载脚本
==================
从 GitHub (ryanoasis/nerd-fonts) 下载 Nerd Font 字体文件到项目本地 fonts/ 目录。

支持的字体 (通过命令行参数选择):
  - jetbrains  → JetBrainsMono Nerd Font (推荐, 等宽编程字体)
  - cascadadia → CaskaydiaCove Nerd Font (Windows Terminal 默认风格)
  - fira       → FiraCode Nerd Font
  - hack       → Hack Nerd Font
  - meslo      → Meslo Nerd Font

用法:
    python download_font.py              # 默认下载 JetBrains Mono
    python download_font.py jetbrains    # 指定字体
    python download_font.py --list       # 列出可用字体

下载后, 在 .env 中设置:
    FONT_FILE=fonts/JetBrainsMonoNerdFont-Regular.ttf
"""

import os
import sys
import urllib.request
import zipfile
import shutil
import json

# Nerd Font 下载配置
# GitHub Releases API: https://api.github.com/repos/ryanoasis/nerd-fonts/releases/latest
NF_REPO = "ryanoasis/nerd-fonts"
NF_API = f"https://api.github.com/repos/{NF_REPO}/releases/latest"

# 字体名称映射: 用户输入 → Nerd Font 发布名称
FONT_MAP = {
    "jetbrains": "JetBrainsMono",
    "cascadia": "CaskaydiaCove",
    "cascadia-cove": "CaskaydiaCove",
    "fira": "FiraCode",
    "fira-code": "FiraCode",
    "hack": "Hack",
    "meslo": "Meslo",
    "mono": "JetBrainsMono",
}

# 推荐的字体文件 (Regular + Bold)
PREFERRED_FILES = {
    "JetBrainsMono": "JetBrainsMonoNerdFont-Regular.ttf",
    "CaskaydiaCove": "CaskaydiaCoveNerdFont-Regular.ttf",
    "FiraCode": "FiraCodeNerdFont-Regular.ttf",
    "Hack": "HackNerdFont-Regular.ttf",
    "Meslo": "MesloLGLNerdFont-Regular.ttf",
}

FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def get_latest_release_info():
    """获取 Nerd Fonts 最新 release 信息."""
    print("正在查询最新版本...")
    req = urllib.request.Request(NF_API, headers={"Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_font(font_key: str) -> str | None:
    """下载指定 Nerd Font 到 fonts/ 目录, 返回字体文件路径."""
    font_name = FONT_MAP.get(font_key.lower(), "JetBrainsMono")
    preferred = PREFERRED_FILES.get(font_name, f"{font_name}NerdFont-Regular.ttf")

    os.makedirs(FONTS_DIR, exist_ok=True)

    # 检查是否已下载
    dest_path = os.path.join(FONTS_DIR, preferred)
    if os.path.exists(dest_path):
        print(f"✓ 字体已存在: {dest_path}")
        return dest_path

    try:
        release = get_latest_release_info()
        tag = release.get("tag_name", "latest")
        print(f"最新版本: {tag}")

        # 查找匹配的 zip 资产
        assets = release.get("assets", [])
        zip_name = f"{font_name}.zip"
        download_url = None
        for asset in assets:
            if asset.get("name", "").lower() == zip_name.lower():
                download_url = asset.get("browser_download_url")
                break

        if not download_url:
            # 模糊匹配
            for asset in assets:
                aname = asset.get("name", "").lower()
                if font_name.lower() in aname and aname.endswith(".zip"):
                    download_url = asset.get("browser_download_url")
                    zip_name = asset.get("name")
                    break

        if not download_url:
            print(f"✗ 未找到字体 {font_name} 的下载链接")
            print(f"  可用资产: {[a.get('name') for a in assets[:10]]}...")
            return None

        # 下载 zip
        zip_path = os.path.join(FONTS_DIR, zip_name)
        print(f"正在下载 {zip_name} ...")
        urllib.request.urlretrieve(download_url, zip_path)
        print(f"✓ 下载完成: {zip_path}")

        # 解压并提取 Regular 字体
        print("正在解压...")
        extract_dir = os.path.join(FONTS_DIR, f"_tmp_{font_name}")
        os.makedirs(extract_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        # 查找目标字体文件
        found = None
        for root, dirs, files in os.walk(extract_dir):
            for f in files:
                if f.lower() == preferred.lower():
                    found = os.path.join(root, f)
                    break
                if f.lower().endswith("-regular.ttf") and font_name.lower() in f.lower():
                    found = os.path.join(root, f)
            if found:
                break

        if not found:
            # 取第一个 ttf
            for root, dirs, files in os.walk(extract_dir):
                for f in files:
                    if f.lower().endswith(".ttf") and "Mono" in f:
                        found = os.path.join(root, f)
                        break
                if found:
                    break

        if found:
            shutil.copy2(found, dest_path)
            print(f"✓ 字体已安装: {dest_path}")
        else:
            print(f"✗ 未在压缩包中找到 {preferred}")

        # 清理临时文件
        shutil.rmtree(extract_dir, ignore_errors=True)
        os.remove(zip_path)

        return dest_path if os.path.exists(dest_path) else None

    except Exception as e:
        print(f"✗ 下载失败: {e}")
        return None


def list_fonts():
    """列出可用字体."""
    print("可用 Nerd Fonts:")
    print("-" * 40)
    for key, name in FONT_MAP.items():
        preferred = PREFERRED_FILES.get(name, "")
        print(f"  {key:15s} → {name:20s} ({preferred})")
    print("-" * 40)
    print("用法: python download_font.py <字体名>")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return

    if sys.argv[1] in ("--list", "-l"):
        list_fonts()
        return

    font_key = sys.argv[1]
    result = download_font(font_key)
    if result:
        print(f"\n✓ 完成! 字体路径: {result}")
        print(f"\n请在 .env 中设置:")
        print(f"  FONT_FILE={os.path.relpath(result, os.path.dirname(os.path.abspath(__file__)))}")
    else:
        print("\n✗ 下载失败, 请检查网络或手动下载")
        sys.exit(1)


if __name__ == "__main__":
    main()
