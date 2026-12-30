import argparse
import importlib.metadata
import os
import platform
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import ezdxf
from filelock import FileLock

from .art import board, check_pdf, roundtrip
from .io import (
    ROOT,
    W,
    blender,
    digest,
    dump,
    inspect,
    inventory,
    require,
    run,
    write,
)
from .plan import contract, plan, registry, report
from .runner import execute


def doctor():
    info = dict(
        os=platform.platform(),
        python=sys.version,
        free=shutil.disk_usage(".").free,
        packages={
            d.metadata["Name"]: d.version for d in importlib.metadata.distributions()
        },
        skill=[
            str(p)
            for p in (
                Path.home() / ".agents/skills/auto-design",
                Path(".agents/skills/auto-design"),
            )
            if (p / "SKILL.md").exists()
        ],
    )
    with tempfile.TemporaryDirectory(dir=W) as tmp:
        root = Path(tmp).resolve()

        def probe(name, fn, fix):
            try:
                info[name] = dict(status="ready", evidence=fn())
            except Exception as e:
                info[name] = dict(status="blocked", error=str(e), remedy=fix)

        def pdf():
            txt = root / "中文.txt"
            write(txt, "景观设计")
            path = root / "A0.pdf"
            board("展板", [[("说明", txt)]], path)
            check_pdf(path, 1, root)
            return digest(path)

        def dwg():
            d = ezdxf.new("R2018", units=4)
            d.modelspace().add_line((0, 0), (1, 1))
            d.modelspace().add_circle((3, 2), 2)
            d.saveas(root / "a.dxf")
            return dict(
                version=run(["dwg2dxf", "--version"]).splitlines()[0],
                log=roundtrip(root / "a.dxf", root / "a.dwg"),
            )

        def scene():
            from PIL import Image

            src = root / "test.json"
            model = root / "a.blend"
            png = root / "a.png"
            write(
                src,
                dict(
                    site_boundary=[[0, 0], [6, 0], [6, 5], [0, 5]],
                    design_entities=[],
                    materials={},
                ),
            )
            blender("build", src, model)
            blender("render", src, model, "aerial", png)
            with Image.open(png) as im:
                im.load()
                require(im.width == 1600, "渲染失败")
            return digest(png)

        probe("pdf", pdf, "uv sync --locked")
        probe("dwg", dwg, "brew install libredwg 或安装 GNU LibreDWG")
        probe("blender", scene, "见 README 的 bpy 安装命令")
    write(W / "preflight.json", info)
    return info


def prepare(project):
    require(
        not project.resolve().is_relative_to(ROOT),
        "请在工具目录外创建项目，或使用 begin",
    )
    project.mkdir(exist_ok=True, parents=True)
    os.chdir(project.resolve())
    for root in ("input", "workspace", "reports", "output"):
        p = Path(root)
        require(not p.is_symlink(), "目录链接")
        if p.exists():
            for q in p.rglob("*"):
                require(
                    not q.is_symlink()
                    and (
                        q.is_dir()
                        or (q.is_file() and (root == "input" or q.stat().st_nlink == 1))
                    ),
                    "拒绝链接或特殊文件 " + str(q),
                )
        else:
            p.mkdir()
    marker = W / ".autodesign"
    if not marker.exists():
        require(
            not any(W.iterdir()) and not any(Path("reports").iterdir()),
            "已有工作文件，请改用独立项目",
        )
        write(marker, "1")
    for folder in ["design", "logs", "results", "models", "evidence"]:
        (W / folder).mkdir(exist_ok=True)
    require(shutil.disk_usage(".").free > 256 * 1024**2, "磁盘空间不足")


def begin(parent=None):
    from datetime import date

    base = (parent or Path.home() / "Documents" / "AutoDesign").resolve()
    require(not base.is_relative_to(ROOT), "请在工具目录外保存项目")
    base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"设计-{date.today()}-", dir=base))


def finish(c, psd=False):
    data = execute(c, "validate")
    require(
        data["tasks"] and all(t["status"] == "PASSED" for t in data["tasks"].values()),
        "存在未完成任务，未导出",
    )
    passed = data["status"] == "PASS"
    label = "正式交付" if passed else "待复核"
    root = Path("交付成果")
    require(not root.is_symlink(), "交付目录不能是链接")
    root.mkdir(exist_ok=True)
    dest = root / (label + "-" + data["fingerprint"][:16] + ("-PSD" if psd else ""))
    entries = {}
    named = {row["path"]: name for name, row in data["files"].items()}
    submission = "提交文件" if passed else "待复核文件"
    for key, rows in data["artifacts"].items():
        for i, row in enumerate(rows, 1):
            p = Path(row["path"])
            name = named.get(str(p))
            rel = (
                Path(submission) / name
                if name
                else Path("设计文件") / f"{key}-{i:02}{p.suffix}"
            )
            require(
                p.is_relative_to(W)
                and ".." not in p.parts
                and digest(p) == row["sha256"],
                "成果已变化",
            )
            entries[rel] = p
    boards = [
        (rel, p)
        for rel, p in entries.items()
        if p.suffix == ".pdf" and p.with_suffix(".layout.json").exists()
    ]
    require(not psd or boards, "无展板可分层")
    for name in ("验收报告.md", "交付清单.md"):
        entries[Path(name)] = Path("reports") / name
    require(not dest.is_symlink(), "拒绝链接")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "export"
        # Validation timings vary between checks of the same files.
        for task in data["tasks"].values():
            task.pop("seconds", None)
        snapshot = Path(tmp) / "validation.json"
        write(snapshot, data)
        entries[Path("validation.json")] = snapshot
        for rel, p in entries.items():
            q = stage / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            require(not q.exists(), "文件名冲突")
            shutil.copyfile(p, q)
            require(digest(q) == digest(p), "导出校验失败")
        if psd:
            from .layers import export_psd

            for rel, p in boards:
                layer = rel.with_suffix(".psd")
                require(layer not in entries, "分层文件名冲突")
                export_psd(p, stage / layer)
                entries[layer] = stage / layer
        if dest.exists():
            for rel in entries:
                q = dest / rel
                require(
                    not q.parent.is_symlink()
                    and not q.is_symlink()
                    and q.is_file()
                    and digest(q) == digest(stage / rel),
                    "已有交付冲突，保留原件",
                )
        else:
            stage.rename(dest)
    return dict(
        status=data["status"], delivery=str(dest.resolve()), project=str(Path.cwd())
    )


def main():
    parser = argparse.ArgumentParser(prog="autodesign")
    parser.add_argument(
        "command",
        choices=[
            "init",
            "begin",
            "finish",
            "inspect",
            "doctor",
            "check",
            "contract",
            "plan",
            "task",
            "run",
            "resume",
            "validate",
            "repair",
            "stage",
            "status",
            "package",
            "registry",
        ],
    )
    parser.add_argument("action", nargs="?")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--id")
    parser.add_argument("--result", type=Path)
    parser.add_argument("--psd", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        output = sys.stdout
        prepare(
            begin(args.project)
            if args.command == "begin"
            else args.project or Path(".")
        )
        with (
            FileLock(str(W / ".project.lock.tmp"), timeout=1),
            redirect_stdout(sys.stderr),
        ):
            cmd = args.command
            if cmd in ("init", "begin"):
                out = {"project": str(Path.cwd())}
            elif cmd == "registry":
                out = registry()
            elif cmd == "doctor":
                out = doctor()
            elif cmd == "inspect":
                out = inspect()
            elif cmd == "check":
                out = dict(doctor=doctor(), inventory=inspect())
            else:
                c = contract()
                if cmd == "finish":
                    out = finish(c, args.psd)
                elif cmd in ("contract", "plan"):
                    require(
                        cmd == "plan" or args.action == "validate", "contract validate"
                    )
                    require(
                        inventory()
                        == sorted(
                            [s.model_dump() for s in c.sources], key=lambda s: s["file"]
                        ),
                        "合同证据与输入不符",
                    )
                    write(W / "contract.json", c.model_dump())
                    out = report(c, plan(c))
                else:
                    if cmd == "task":
                        require(
                            args.action in ("run", "record", "ready"),
                            "task ready/run/record",
                        )
                        cmd = "task" if args.action == "run" else args.action
                    if cmd in ("stage", "record", "task"):
                        require(args.id, "缺 --id")
                    if cmd == "record":
                        require(
                            args.result
                            and args.result.resolve().is_relative_to(W.resolve()),
                            "结果须在 workspace",
                        )
                        require(
                            plan(c).get(args.id, {}).get("handler_type") == "agent",
                            "仅 agent 可 record",
                        )
                    out = execute(c, cmd, args.id, args.result)
            print(dump(out), file=output)
            if (
                cmd in ("record", "task")
                and out["tasks"][args.id]["status"] != "PASSED"
            ):
                return 4
            if cmd in ("validate", "package", "finish"):
                return {"PASS": 0, "BLOCKED": 3, "PARTIAL": 5, "NEEDS_REVIEW": 6}[
                    out["status"]
                ]
    except Exception as e:
        print(dump(dict(error=str(e))), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
