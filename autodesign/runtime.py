"""Portable Blender for the Skill launcher. Never modify system installations."""

import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from functools import cache

from .data import digest

VERSION = "4.5.3"
# https://download.blender.org/release/Blender4.5/blender-4.5.3.sha256
FILES = {
    ("Darwin", "arm64"): (
        "macos-arm64.dmg",
        "73ea841053b55404bb3a71a9a22366f1f8821787fe5c899f8b55a7fff929d01b",
    ),
    ("Darwin", "x86_64"): (
        "macos-x64.dmg",
        "c1fd8f30eef1b37918659ad65c504d30cebd3e5bac74dd54f7df1a311aeebe18",
    ),
    ("Windows", "AMD64"): (
        "windows-x64.zip",
        "6b657c8bdd3a7b65b07b9e1ae17eb4be7dd4aa23121da7f3d3354fc2551330a7",
    ),
    ("Linux", "x86_64"): (
        "linux-x64.tar.xz",
        "975c58fcb244273838534bba771e64ad87739216b0f9b39a888531a49a72d845",
    ),
}


def unpack(archive, tmp):
    if archive.suffix == ".dmg":
        mount = tmp / "volume"
        mount.mkdir()
        subprocess.run(
            [
                "/usr/bin/hdiutil",
                "attach",
                "-readonly",
                "-nobrowse",
                "-mountpoint",
                str(mount),
                str(archive),
            ],
            check=True,
            stdout=sys.stderr,
        )
        try:
            subprocess.run(
                [
                    "/usr/bin/ditto",
                    str(mount / "Blender.app"),
                    str(tmp / "Blender.app"),
                ],
                check=True,
            )
        finally:
            subprocess.run(
                ["/usr/bin/hdiutil", "detach", str(mount)],
                check=True,
                stdout=sys.stderr,
            )
        return tmp / "Blender.app"
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as f:
            f.extractall(tmp)
    else:
        with tarfile.open(archive) as f:
            f.extractall(tmp, filter="data")
    return tmp / archive.name.removesuffix(".zip").removesuffix(".tar.xz")


def install(home, target, binary):
    key = platform.system(), platform.machine()
    if key not in FILES:
        raise RuntimeError(f"不支持自动安装 {key}，请设置 BLENDER")
    suffix, expected = FILES[key]
    print(f"AutoDesign · 正在下载并校验 Blender {VERSION}", file=sys.stderr)
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as folder:
        tmp = Path(folder)
        archive = tmp / f"blender-{VERSION}-{suffix}"
        url = "https://download.blender.org/release/Blender4.5/" + archive.name
        with (
            urllib.request.urlopen(url, timeout=120) as response,
            archive.open("wb") as dest,
        ):
            shutil.copyfileobj(response, dest)
        if digest(archive) != expected:
            raise RuntimeError("Blender 下载校验失败，未安装，请检查网络后重试")
        source = unpack(archive, tmp)
        if not (source / binary).is_file():
            raise RuntimeError("Blender 安装包缺少可执行文件")
        try:
            source.rename(target)
        except OSError:
            if not (target / binary).is_file():
                raise


@cache
def resolve_blender(home):
    if os.getenv("BLENDER"):
        explicit = shutil.which(os.environ["BLENDER"])
        if not explicit:
            raise RuntimeError("BLENDER 路径无效，请更正或取消该变量后重试")
        return str(Path(explicit).resolve())
    binary = {"darwin": "Contents/MacOS/Blender", "win32": "blender.exe"}.get(
        sys.platform, "blender"
    )
    target = home / (
        f"blender-{VERSION}" + (".app" if sys.platform == "darwin" else "")
    )
    candidates = [
        target / binary,
        Path(__file__).resolve().parents[1] / ".tools/Blender.app" / binary,
    ]
    if sys.platform == "darwin":
        candidates += [
            base / "Blender.app" / binary
            for base in (Path("/Applications"), Path.home() / "Applications")
        ]
    elif sys.platform == "win32":
        candidates.append(
            Path(os.environ.get("ProgramFiles", "C:/Program Files"))
            / "Blender Foundation/Blender 4.5"
            / binary
        )
    on_path = shutil.which("blender")
    if on_path:
        candidates.append(Path(on_path))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            result = subprocess.run(
                [str(path), "--disable-autoexec", "--version"],
                capture_output=True,
                timeout=20,
            )
            if result.returncode == 0 and result.stdout.startswith(b"Blender 4.5."):
                return str(path.resolve())
        except (OSError, subprocess.TimeoutExpired):
            continue
    if target.exists():
        raise RuntimeError(f"请检查已安装的 Blender 或设置 BLENDER，未覆盖 {target}")
    install(home, target, binary)
    return str(target / binary)
