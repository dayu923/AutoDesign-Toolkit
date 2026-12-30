import argparse
import json
import platform
import shutil
import subprocess
import sys
import zipfile
from importlib.metadata import version
from pathlib import Path

from .check import audit, book, fingerprint, image_ok, preflight, mark_conflicts
from .data import Building, Style, digest, read, save
from .parse import inspect, parse
from .results import begin, collect
from .delivery import sheet, title
from .scene import backend, blender, compose, execute, concept_scene
from .concepts import Concept, DOMAINS


def inventory(root):
    return {
        p.name: digest(p) for p in sorted((root / "input").iterdir()) if p.is_file()
    }


def keys(job, name):
    task = job["tasks"][name]
    return fingerprint(
        [
            digest(backend),
            job.get("paper_y_down", False),
            digest(backend.with_name("studio.py")),
            job.get("domain"),
            task["build"],
            job["lights"],
            job["default"],
            job["palette"] if name != "base" else "white",
        ]
    )


def pending(w, job, state, names, render=True, verify=False):
    tasks = {}
    seen = set()
    for name, t in job["tasks"].items():
        if name not in names:
            continue
        files = [name + ".blend"]
        if t.get("verify"):
            files.append(name + ".glb")
        rebuild = state.get(name) != keys(job, name) or any(
            not (w / "models" / p).exists() or state.get(p) != digest(w / "models" / p)
            for p in files
        )
        views = {}
        if render:
            for path, v in t["views"].items():
                h = digest(w / path) if (w / path).exists() else None
                if (
                    rebuild
                    or h in seen
                    or state.get(path) != h
                    or not image_ok(w / path, v, state.get(files[0]))
                ):
                    views[path] = v
                seen.add(h)
        check = t.get("verify") and (
            verify or rebuild or not (w / "models" / f"{name}.check.json").exists()
        )
        if rebuild or views or check:
            tasks[name] = dict(
                build=t["build"] if rebuild else None, views=views, verify=check
            )
    return dict(job, tasks=tasks)


def register(w, job, changes, state):
    for name, t in changes["tasks"].items():
        if t.get("build"):
            state[name] = keys(job, name)
            for ext in [".blend", ".glb"]:
                file = w / "models" / (name + ext)
                if file.exists():
                    state[file.name] = digest(file)
        for path in t["views"]:
            state[path] = digest(w / path)
    save(w / "state.json", state)


def run(a):
    root = a.project.resolve()
    w = root / "workspace"
    src = root / "input"
    cmd = a.command
    if cmd == "begin":
        return begin()
    if cmd == "live":
        from .live import request

        return request(root, a.action or "start")
    if (
        cmd == "check"
        and not (root / "brief.json").exists()
        and not any((src / f).is_file() for f in ("building.json", "review.json"))
    ):
        raise ValueError(
            "缺少 input/building.json 或 input/review.json，请先准备平面数据。"
        )
    if cmd == "doctor":
        if not shutil.which(blender()):
            raise ValueError(
                "找不到 Blender，请安装 Blender 4.5 并设置 BLENDER 为可执行文件路径。平面复核可直接使用 check。"
            )
        return dict(
            python=platform.python_version(),
            platform=platform.platform(),
            dependencies={
                p: version(p)
                for p in ["pymupdf", "shapely", "pydantic", "ezdxf", "pillow"]
            },
            blender=subprocess.check_output(
                [blender(), "--version"], timeout=30, text=True
            ).splitlines()[0],
            free_GB=shutil.disk_usage(root).free // 10**9,
        )
    for folder in [w, src, root / "reports", root / "video"]:
        if folder.is_symlink() or (
            folder.exists() and any(p.is_symlink() for p in folder.rglob("*"))
        ):
            raise ValueError("symlink")
    d = w / "design"
    d.mkdir(exist_ok=True, parents=True)
    if cmd == "inspect":
        path = (root / a.input).resolve()
        if not path.is_relative_to(src):
            raise ValueError("input/")
        return {k: v for k, v in inspect(path, d).items() if k != "pages"}
    inputs = inventory(root) if src.is_dir() else {}
    brief = root / "brief.json"
    if brief.is_symlink():
        raise ValueError("brief symlink")
    brief_hash = digest(brief) if brief.exists() else None
    if cmd == "style":
        return Style.model_validate(read(src / "style.json")).model_dump()
    if cmd == "finish" or (cmd == "validate" and a.stage != "building"):
        job = read(w / "planned.json")
        state = read(w / "state.json")
        if state.get("plan_hash") != digest(w / "planned.json"):
            raise ValueError("plan changed, run resume")
        if inputs != state.get("inputs") or state.get("brief") != brief_hash:
            raise ValueError("inputs changed")
        for name in ["base", "house"]:
            for ext in [".blend", ".glb"]:
                if digest(w / "models" / (name + ext)) != state[name + ext]:
                    raise ValueError("model changed")
        execute(w, dict(job, tasks={k: {"verify": True} for k in ("base", "house")}))
        result = summary(audit(w, job, state, inputs))
        if cmd == "finish" and result["status"] in ("PASS", "NEEDS_REVIEW"):
            result.update(collect(root, job, a.output, video=a.video, keep=a.keep_work))
        return result
    request_data = read(brief) if brief.exists() else {}
    if request_data.get("domain") in DOMAINS:
        if any(
            key in inputs
            for key in (
                "building.json",
                "review.json",
                "furniture.json",
                "style.json",
                "cameras.json",
            )
        ):
            raise ValueError(
                "非住宅任务请在独立项目中使用 brief.json，不能忽略已有住宅输入"
            )
        if a.variant or cmd == "facade" or a.stage == "facade":
            raise ValueError("立面变体仅适用于建筑项目")
        b = Concept.model_validate(request_data)
        job = concept_scene(w, b, a.preset, a.full)
        if cmd in ("parse", "check", "validate") or (
            cmd == "stage" and a.stage == "building"
        ):
            return dict(
                status="PASS",
                domain=b.domain,
                components=len(job["tasks"]["house"]["build"]),
                scope="参数、尺寸和标准单元间距检查，附加构件干涉及工程可行性需人工复核",
            )
    else:
        sources = {
            k: v
            for k, v in inputs.items()
            if k in ("review.json", "building.json") or k.endswith(".pdf")
        }
        token = fingerprint([sources, digest(Path(__file__).with_name("parse.py"))])
        cache = w / "parse-cache.json"
        model = d / "building.json"
        if (
            cmd != "parse"
            and cache.exists()
            and model.exists()
            and read(cache) == [token, digest(model)]
        ):
            b = Building.model_validate(read(model))
        else:
            b = parse(root, d)
            save(cache, [token, digest(model)])
        review = preflight(b)
        save(root / "reports/preflight.json", review)
        if review["conflicts"]:
            if not (src / "building.json").exists():
                mark_conflicts(root, b, review)
            return dict(
                **review,
                message="平面复核未通过，已在建模前停止。请先核对图纸和建模假设。",
            )
        if cmd in ["parse", "validate", "check"]:
            return dict(**review, floors=len(b.floors), evidence=b.evidence)
        choice = w / "selection.json"
        if cmd == "facade" and a.action == "select":
            if not a.variant:
                raise ValueError("--variant")
            save(choice, a.variant)
        variant = a.variant or (read(choice) if choice.exists() else None)
        job = compose(
            w,
            b,
            variant,
            a.preset,
            a.full or cmd in ("facade", "build") or a.stage in ("base", "facade"),
        )
    job["preset"] = a.preset
    job["pdf"] = a.pdf
    job["edit"] = a.edit
    before = (
        read(w / "planned.json")["tasks"]["house"]["views"]
        if (w / "planned.json").exists()
        else {}
    )
    selected = job["tasks"]["house"]["views"]
    job["sheets"] = {
        file: f"精选/{i:02d} {selected[file].get('caption', title(Path(file).stem))}.jpg"
        for i, file in enumerate(selected, 1)
    }
    tasks = job["tasks"]
    contract = dict(
        schema_version="1.0",
        project_id=b.project_id,
        sources=inputs,
        assumptions=b.assumptions,
        preset=a.preset,
        deliverables=list(job["sheets"].values()),
        changes=dict(
            added=sorted(selected.keys() - before.keys()),
            removed=sorted(before.keys() - selected.keys()),
            same_view=[k for k in selected if before.get(k) == selected[k]],
        ),
        totals=dict(
            final=len(selected),
            candidate=sum(
                len(t["views"]) for k, t in tasks.items() if k.startswith("V")
            ),
            white=len(tasks["base"]["views"]),
            models=2 if a.edit else 0,
            pdf=int(a.pdf),
        ),
    )
    save(root / "reports/contract.json", contract)
    if cmd in ["plan", "interior"] or (cmd == "facade" and a.action == "select"):
        return dict(
            deliverables=contract["deliverables"],
            totals=contract["totals"],
            changes=contract["changes"],
        )
    if cmd == "stage":
        if not a.stage:
            raise ValueError("--stage")
        cmd = a.stage
    if cmd == "building":
        return dict(floors=len(b.floors))
    names = set(tasks)
    if cmd in ["base", "build"]:
        names = {"base"}
    if cmd == "facade":
        names = {a.variant} if a.variant else names - {"base", "house"}
    if cmd in ["compose", "export", "render"]:
        names = {"house"}
    state = read(w / "state.json") if (w / "state.json").exists() else {}
    if a.preset == "high" and shutil.disk_usage(root).free < 5 * 1024**3:
        raise ValueError("disk")
    changes = pending(
        w, job, state, names, cmd not in ["compose", "export"] and a.action != "build"
    )
    for name, task in changes["tasks"].items():
        step = dict(changes, tasks={name: task})
        execute(w, step)
        register(w, job, step, state)
    if names != set(tasks):
        return dict(processed=list(changes["tasks"]))
    save(w / "planned.json", job)
    save(
        w / "design/scene_manifest.json",
        {
            "base_hash": fingerprint(tasks["base"]["build"]),
            "models": {
                key: value
                for key, value in state.items()
                if key.endswith((".blend", ".glb"))
            },
            "objects": {
                f"{i:04}_{part[0]}_{part[1]}": part
                for i, part in enumerate(tasks["house"]["build"])
            },
            "fields": ["floor", "group", "material", "x", "y", "z", "X", "Y", "Z"],
            "units": "mm",
        },
    )
    save(
        w / "design/assets.json",
        {
            "source": "local procedural geometry, no third-party models or textures",
            "generator_sha256": digest(Path(__file__).with_name("geometry.py")),
            "materials": job["palette"],
            "items": read(d / "interior.json")["items"],
        },
    )
    state["brief"] = brief_hash
    # Retire only sheets generated and unchanged since the previous run.
    for path, h in list(state.items()):
        if not path.startswith("精选/") or path in job["sheets"].values():
            continue
        old = w / path
        if old.parent == w / "精选" and old.is_file() and digest(old) == h:
            archived = w / "previous" / h
            archived.mkdir(exist_ok=True, parents=True)
            old.replace(archived / old.name)
            del state[path]
    sheet_data = read(d / "building.json")
    for file, path in job["sheets"].items():
        target = w / path
        target.parent.mkdir(exist_ok=True)
        layout_key = fingerprint(
            [
                state[file],
                digest(w / "design/building.json"),
                digest(Path(__file__).with_name("delivery.py")),
            ]
        )
        if (
            target.exists()
            and state.get(path) == digest(target)
            and state.get("layout_" + path) == layout_key
        ):
            continue
        state["layout_" + path] = layout_key
        sheet(w, file, selected[file], sheet_data).save(
            target, quality=96, subsampling=0
        )
        state[path] = digest(target)
    if a.pdf:
        book(w, job)
        state["proposal.pdf"] = digest(w / "proposal.pdf")
    state["plan_hash"] = digest(w / "planned.json")
    state["inputs"] = inputs
    save(w / "state.json", state)
    report = audit(w, job, state, inputs)
    if cmd == "package" and report["status"] != "FAIL":
        with zipfile.ZipFile(
            root / "reports/精选概念稿.zip", "w", zipfile.ZIP_DEFLATED
        ) as archive:
            for path in job["sheets"].values():
                archive.write(w / path, Path(path).name)
            if a.pdf:
                archive.write(w / "proposal.pdf", "方案图册.pdf")
            if a.edit:
                for ext in ("blend", "glb"):
                    archive.write(w / f"models/house.{ext}", f"house.{ext}")
    return dict(**summary(report), processed=list(changes["tasks"]))


def summary(report):
    return dict(
        status=report["status"],
        checks=len(report["checks"]),
        failed=[r for r in report["checks"] if r["status"] == "FAIL"],
        blocked=[r for r in report["checks"] if r["status"] == "BLOCKED"],
    )


def main():
    parser = argparse.ArgumentParser(prog="autodesign")
    parser.add_argument(
        "command",
        choices=[
            "live",
            "doctor",
            "begin",
            "finish",
            "check",
            "plan",
            "inspect",
            "parse",
            "validate",
            "run",
            "resume",
            "repair",
            "stage",
            "build",
            "style",
            "facade",
            "interior",
            "compose",
            "render",
            "export",
            "package",
        ],
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=[
            "validate",
            "build",
            "preview",
            "select",
            "record",
            "start",
            "pause",
            "resume",
            "replay",
            "status",
        ],
    )
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument(
        "--stage", choices=["building", "base", "facade", "compose", "render"]
    )
    parser.add_argument("--variant", "--select-variant", choices=["V01", "V02", "V03"])
    parser.add_argument("--input")
    parser.add_argument("--output", type=Path, help="finish 成果父目录")
    parser.add_argument(
        "--video", action="store_true", help="finish 时编码并收录本次录像"
    )
    parser.add_argument(
        "--keep-work", action="store_true", help="保留临时项目供后续修改"
    )
    parser.add_argument(
        "--preset", choices=["preview", "standard", "high"], default="preview"
    )
    parser.add_argument("--pdf", action="store_true")
    parser.add_argument("--edit", action="store_true")
    parser.add_argument(
        "--full", action="store_true", help="包含全量工作视角及白模候选预览"
    )
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--formats", choices=["blend,glb"])
    args = sys.argv[1:]
    try:
        result = run(
            parser.parse_args(args[1:] if args[:1] == ["architecture"] else args)
        )
        print(json.dumps(result, ensure_ascii=False))
        return {"FAIL": 1, "BLOCKED": 2}.get(result.get("status"), 0)
    except Exception as e:
        print(
            json.dumps(dict(status="BLOCKED", error=str(e)), ensure_ascii=False),
            file=sys.stderr,
        )
        return 2
