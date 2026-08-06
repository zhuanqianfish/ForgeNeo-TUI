#!/usr/bin/env python
"""
ForgeUI Neo TUI — 依赖安装 / 检测脚本
=====================================
首次启动时由 run.bat / run.ps1 / run.sh 调用:
  检测 requirements.txt 中的依赖是否已正确安装, 缺失则自动 pip 安装。
检测结果写入 configs/.deps_checked (指纹 = requirements.txt 内容哈希),
除非用户手动再次运行 `python install.py --force`, 否则只检测一次。

用法:
    python install.py            # 首次检测并安装缺失依赖 (已检测过则快速跳过)
    python install.py --force    # 强制重新检测并安装
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
REQ = os.path.join(ROOT, "requirements.txt")
MARKER = os.path.join(ROOT, "configs", ".deps_checked")

HEADER = "ForgeUI Neo TUI 依赖检查"


def _req_fingerprint() -> str:
    """requirements.txt 内容指纹, 用于判断依赖清单是否变化."""
    try:
        with open(REQ, encoding="utf-8") as f:
            return hashlib.md5(f.read().encode("utf-8")).hexdigest()
    except Exception:
        return ""


def _read_marker() -> str:
    try:
        with open(MARKER, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _write_marker(fp: str) -> None:
    try:
        os.makedirs(os.path.join(ROOT, "configs"), exist_ok=True)
        with open(MARKER, "w", encoding="utf-8") as f:
            f.write(fp)
    except Exception:
        pass


def _parse_requirements() -> list[str]:
    """解析 requirements.txt, 返回完整依赖规格 (去掉注释/空行/环境标记)."""
    specs: list[str] = []
    try:
        with open(REQ, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                # 去掉环境标记 (; python_version ...)
                line = line.split(";")[0].strip()
                if not line:
                    continue
                specs.append(line)
    except Exception:
        pass
    return specs


def _spec_ok(spec: str) -> bool:
    """单个依赖规格是否已被满足."""
    # 包名 = 第一个非空字符前的部分 (去掉 [extra] 与版本约束)
    base = spec.split("[")[0].strip()
    name = ""
    for op in (">=", "==", "<=", "~=", "!=", ">", "<"):
        if op in base:
            name = base.split(op)[0].strip()
            break
    else:
        name = base
    if not name:
        return True

    try:
        installed = md.version(name)
    except md.PackageNotFoundError:
        installed = ""

    if not installed:
        return False
    try:
        from packaging.requirements import Requirement

        return Requirement(spec).specifier.contains(installed)
    except Exception:
        # 无 packaging 或规格解析失败时, 仅检查包是否已安装
        return bool(installed)


def check_requirements() -> list[str]:
    """返回未满足的依赖规格列表."""
    specs = _parse_requirements()
    return [s for s in specs if not _spec_ok(s)]


def install() -> bool:
    """按 requirements.txt 安装缺失依赖."""
    cmd = [sys.executable, "-m", "pip", "install", "-r", REQ]
    print("执行:", " ".join(cmd))
    try:
        return subprocess.run(cmd, cwd=ROOT).returncode == 0
    except Exception as e:
        print(f"  无法启动 pip: {e}")
        return False


def main() -> int:
    # 保证中文输出在任何控制台/重定向下都按 UTF-8 编码
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    force = "--force" in sys.argv or "-f" in sys.argv
    print(f"== {HEADER} ==")

    fp = _req_fingerprint()
    if not force and _read_marker() == fp:
        print("[OK] 依赖已就绪 (此前已检测过, 跳过本次检测)")
        print("    如需强制重新检测: python install.py --force")
        return 0

    missing = check_requirements()
    if not missing:
        print("[OK] 依赖已全部满足")
        _write_marker(fp)
        return 0

    print(f"[检测] 缺失或版本不符的依赖 ({len(missing)}):")
    for m in missing:
        print(f"  - {m}")
    print("[安装] 正在安装缺失依赖 ...")
    if install():
        print("[OK] 依赖安装完成")
        _write_marker(fp)
        return 0
    print("[FAIL] 自动安装失败, 请手动执行: pip install -r requirements.txt")
    return 1


if __name__ == "__main__":
    sys.exit(main())
