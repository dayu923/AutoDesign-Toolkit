"""Separate temporary Skill jobs from portable concept folders."""

import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from .data import digest, read


def jobs():
    home = Path(
        os.environ.get("AUTODESIGN_HOME", Path.home() / ".local/share/auto-design-3d")
    )
    return home.resolve() / "jobs"


def begin():
    parent = jobs()
    if parent.is_symlink():
        raise ValueError("unsafe jobs folder")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = parent / uuid.uuid4().hex
    root.mkdir(mode=0o700)
    (root / "input").mkdir()
    (root / ".temporary").write_text(root.name)
    return {"project": str(root), "temporary": True}


def managed(root):
    marker = root / ".temporary"
    return (
        root.parent == jobs()
        and not root.parent.is_symlink()
        and re.fullmatch("[a-f0-9]{32}", root.name)
        and not marker.is_symlink()
        and marker.is_file()
        and marker.read_text() == root.name
    )


def collect(root, job, output, *, video=False, keep=False):
    w = root / "workspace"
    base = (output or Path.home() / "AutoDesign作品").expanduser().resolve()
    if any(
        base.is_relative_to(p)
        for p in (
            jobs(),
            root / "input",
            w,
            root / "reports",
            root / "video",
            Path(__file__).resolve().parents[1],
        )
    ):
        raise ValueError("请选择工具目录和临时工作区以外的成果目录")
    cleanup = not keep and managed(root)
    if cleanup:
        from .live import status

        allowed = {
            ".temporary",
            "workspace",
            "input",
            "reports",
            "brief.json",
            "video",
            ".DS_Store",
        }
        if any(path.name not in allowed for path in root.iterdir()):
            raise ValueError("临时项目含其他文件，请使用 --keep-work 保留工程")
        live = w / "live"
        if any(
            status(p.parent)["state"] not in ("complete", "offline")
            for p in live.rglob("status.json")
        ):
            raise ValueError("前台任务尚未完成，请等待或保留工作区")
        if not video and ((live / "active-take").exists() or (root / "video").exists()):
            raise ValueError("有录制内容，请用 --video 收录视频或 --keep-work 保留工程")
    files = {}
    for sheet in job["sheets"].values():
        path = w / sheet
        if path.parent != w / "精选" or path.suffix != ".jpg":
            raise ValueError("invalid selected image")
        files[path.name] = path
    if not files or len(files) != len(job["sheets"]):
        raise ValueError("缺少设计图或存在重名")
    if job.get("pdf"):
        files["方案图册.pdf"] = w / "proposal.pdf"
    if job.get("edit"):
        for ext in ("blend", "glb"):
            files[job.get("label", "住宅") + "模型." + ext] = (
                w / "models" / ("house." + ext)
            )
    if video:
        from .movie import encode

        encode(root)
        for name in ("Blender-MCP.mp4", "AutoDesign-20s.mp4"):
            files[name] = root / "video" / name
    project = str(read(w / "design/building.json")["project_id"])
    name = re.sub(r"[^\w -]", "_", project).strip()[:64] or "住宅"
    label = "预览" if job.get("preset", "preview") == "preview" else "概念稿"
    stem = f"{name} - {label}"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base, prefix=".autodesign-") as folder:
        staged = Path(folder) / "results"
        staged.mkdir()
        for filename, source in files.items():
            dest = staged / filename
            if dest.exists() or source.is_symlink() or not source.stat().st_size:
                raise ValueError(f"无法导出 {filename}")
            shutil.copyfile(source, dest)
            if digest(dest) != digest(source):
                raise ValueError(f"复制校验失败 {filename}")
        number = 1
        while True:
            target = base / (stem if number == 1 else f"{stem} ({number})")
            if not target.exists() and not target.is_symlink():
                staged.rename(target)
                break
            number += 1
    result = {"folder": str(target), "files": list(files), "cleaned": False}
    if cleanup:
        try:
            shutil.rmtree(root)
            result["cleaned"] = True
        except OSError as exc:
            result["cleanup_warning"] = str(exc)
    return result
