"""Link only the public entry. The editable installation stays in the toolkit."""

import argparse
import os
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--scope", choices=["global", "project"], default="global")
p.add_argument("--project", type=Path, default=Path.cwd())
p.add_argument("--dry-run", action="store_true")
p.add_argument("--uninstall", action="store_true")
p.add_argument("--upgrade", action="store_true")
a = p.parse_args()
target = (
    Path.home() if a.scope == "global" else a.project.resolve()
) / ".agents/skills/auto-design"
source = root if (root / "SKILL.md").is_file() else root / "skills/auto-design"
print("unlink" if a.uninstall else "link", target, "→", source)
if target.is_symlink() or target.exists():
    if not target.is_symlink() or target.resolve() != source:
        raise SystemExit("冲突，保留已有安装")
if not a.dry_run:
    if a.uninstall:
        if target.is_symlink():
            target.unlink()
    else:
        exe = (
            root
            / ".venv"
            / ("Scripts/autodesign.exe" if os.name == "nt" else "bin/autodesign")
        )
        if a.upgrade or not exe.exists():
            subprocess.run(
                ["uv", "sync", "--locked", "--python", "3.12"],
                cwd=root,
                check=True,
                timeout=600,
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_symlink():
            target.symlink_to(source, target_is_directory=True)
