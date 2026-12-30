"""Explicit local installation for the tested Apple Silicon configuration."""

import json
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def run(*args, timeout=900):
    return subprocess.run(
        args,
        cwd=root,
        check=True,
        timeout=timeout,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ).stdout


if __name__ == "__main__":
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise SystemExit("一键配置仅支持 Apple Silicon macOS")
    for name in ("uv", "cc", "dwgread", "dwg2dxf", "dxf2dwg"):
        if not shutil.which(name):
            raise SystemExit(f"缺少 {name}，请按 README 安装")
    if run("dwg2dxf", "--version").split()[:2] != ["dwg2dxf", "0.15"]:
        raise SystemExit("仅验证 LibreDWG 0.15")
    if any((root / p).exists() or (root / p).is_symlink() for p in (".venv", ".bpy")):
        raise SystemExit("已有环境，请在新解压的工具目录运行，避免覆盖")
    os.environ.pop("UV_PROJECT_ENVIRONMENT", None)
    os.environ.pop("VIRTUAL_ENV", None)
    run("uv", "sync", "--locked", "--no-dev", "--python", "3.12")
    run("uv", "venv", ".bpy", "--python", "3.13")
    run(
        "uv",
        "pip",
        "install",
        "--python",
        ".bpy/bin/python",
        "--only-binary",
        ":all:",
        "-r",
        "requirements-blender.txt",
    )
    run(".venv/bin/python", "scripts/build_dimensions.py")
    with tempfile.TemporaryDirectory() as folder:
        result = json.loads(run(".venv/bin/autodesign", "doctor", "--project", folder))
        for key in ("pdf", "dwg", "blender"):
            print(key, result[key]["status"])
            if result[key]["status"] != "ready":
                raise SystemExit(result[key])
