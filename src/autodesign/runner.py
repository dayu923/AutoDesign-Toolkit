import hashlib
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from .art import board, draw, roundtrip, vector, verify
from .io import (
    ROOT,
    W,
    blender,
    digest,
    dump,
    geometry,
    inventory,
    preview,
    read,
    require,
    write,
)
from .models import Design
from .plan import plan, report


def key(x):
    return hashlib.sha256(dump(x).encode()).hexdigest()


def hashes(paths):
    return {str(p): digest(p) for p in paths if p.is_file()}


def execute(c, mode, only=None, result=None):
    tasks = plan(c)
    items = {i.id: i for i in c.deliverables}
    sources = inventory()
    require(
        sorted(sources, key=lambda x: x["file"])
        == sorted([s.model_dump() for s in c.sources], key=lambda x: x["file"]),
        "输入变化，请重新 inspect 和核对合同来源",
    )
    if mode not in ("validate", "package", "status", "ready"):
        report(c, tasks)
    statepath = W / "state.json"
    state = read(statepath) if statepath.exists() else {}
    runid = uuid.uuid4().hex
    code = key(
        hashes(
            [
                *[
                    Path(__file__).with_name(n + ".py")
                    for n in ("io", "models", "plan", "runner")
                ],
                *(ROOT / "capabilities").glob("*.json"),
                ROOT / "uv.lock",
            ]
        )
    )
    inspect_only = mode in ("validate", "package", "status", "ready")
    selected = set()

    def include(k):
        require(k in tasks, "未知任务 " + k)
        if k in selected:
            return
        selected.add(k)
        for a in tasks[k]["dependencies"]:
            include(a)

    if only:
        for k, t in tasks.items():
            if k == only or (
                mode == "stage"
                and (
                    t["operation"] == only
                    or (only == "cad" and t["operation"] == "dwg")
                )
            ):
                include(k)
        require(selected, "未匹配阶段或任务")
    else:
        selected = set(tasks)
    ir = src = None
    design = W / "design/design.json"
    pages = [
        []
        for _ in range(
            sum(i.quantity.target or 0 for i in items.values() if i.kind == "board")
        )
    ]
    for k, i in items.items():
        if not i.pages or k not in tasks:
            continue
        paths = tasks[k]["expected_outputs"]
        require(len(i.pages) in [1, len(paths)] or not paths, "版面数量不一致")
        for j, p in enumerate(paths):
            n = i.pages[j % len(i.pages)]
            require(n <= len(pages), "页码越界")
            caption = i.name
            if i.views:
                caption += (
                    " · "
                    + {
                        "aerial": "鸟瞰",
                        "entry": "入口",
                        "night": "夜景",
                        "season": "秋色",
                        "court": "廊下会客",
                        "east": "东向",
                        "south": "南向",
                        "west": "西向",
                        "north": "北向",
                    }[i.views[j]]
                )
            pages[n - 1].append((caption, Path(p)))

    def event(k):
        with (W / "logs/events.jsonl").open("a", encoding="utf8") as f:
            import json

            print(
                json.dumps(
                    dict(
                        run_id=runid, time=time.time(), command=mode, id=k, **state[k]
                    ),
                    ensure_ascii=False,
                ),
                file=f,
            )

    for k, t in tasks.items():
        before = time.monotonic()
        cap = t["operation"]
        item = items.get(k)
        paths = list(map(Path, t["expected_outputs"]))
        evidence = paths.copy()
        if cap == "render":
            evidence.extend(p.with_suffix(".camera.json") for p in paths)
        if cap == "board":
            evidence.extend(p.with_suffix(".layout.json") for p in paths)
        deps = t["dependencies"]
        agent = t["handler_type"] == "agent"
        fp = key(
            [
                code,
                hashes(
                    [
                        Path(__file__).with_name(n + ".py")
                        for n in (
                            ["scene"]
                            if cap in ("scene", "render")
                            else []
                            if agent
                            else ["art", "analysis"]
                        )
                    ]
                ),
                t,
                sources,
                c.project.model_dump(),
                [items[a].model_dump() for a in t["deliverable_ids"]],
                [i.model_dump() for i in items.values() if i.kind == "board"]
                if cap == "board"
                else None,
                [
                    r.model_dump()
                    for r in c.requirements
                    if not item or r.id in item.requirements
                ],
                [(a, state[a]["fingerprint"], state[a]["outputs"]) for a in deps],
                [[[name, str(p)] for name, p in page] for page in pages]
                if cap == "board"
                else None,
            ]
        )
        t["input_fingerprint"] = fp
        old = state.get(k, {})
        current = hashes(evidence)
        valid = (
            old.get("status") == "PASSED"
            and old.get("fingerprint") == fp
            and old.get("outputs") == current
            and len(current) == len(evidence)
        )
        s = state[k] = dict(
            status="READY", fingerprint=fp, outputs=current, attempts=0, error=""
        )
        if valid and "conversion" in old:
            s["conversion"] = old["conversion"]
        if not cap:
            s.update(status="BLOCKED", error="BLOCKED_CAPABILITY")
        elif any(state[a]["status"] != "PASSED" for a in deps):
            s.update(status="BLOCKED", error="前置未通过 " + ",".join(deps))
        elif not valid and (
            inspect_only
            or k not in selected
            or (agent and not (mode == "record" and k == only))
            or (mode in ("task", "record") and k != only)
        ):
            s.update(
                status="STALE" if old.get("outputs") else "READY",
                error="需要重新执行或提交 agent 成果",
            )
            if old.get("status") == "FAILED" and old.get("fingerprint") == fp:
                s.update(status="FAILED", error=old.get("error"))
        else:
            if mode == "record" and k == only:
                valid = False
            for attempt in range(1 if valid or agent else 3):
                s.update(status="RUNNING", attempts=attempt + 1, error="")
                if not inspect_only:
                    write(statepath, state)
                try:
                    for p in paths:
                        p.parent.mkdir(exist_ok=True, parents=True)
                    if agent and not valid:
                        require(
                            result
                            and result.is_file()
                            and result.suffix == paths[0].suffix
                            and len(paths) == 1,
                            "需要单个匹配格式的 agent 成果",
                        )
                        candidate = result
                    else:
                        candidate = paths[0]
                    if cap == "design":
                        ir = Design.model_validate(read(candidate))
                        require(ir.project_id == c.project_id, "项目不符")
                        src = next(
                            (
                                Path(a["file"])
                                for a in sources
                                if a["sha256"] == ir.source_hash
                                and a["type"] in ("dwg", "dxf")
                            ),
                            None,
                        )
                        require(src, "缺底图")
                        _, site = geometry(ir, src)
                        if not valid:
                            write(design, ir.model_dump())
                            write(
                                W / "design/site.json",
                                dict(
                                    source_hash=ir.source_hash,
                                    handle=ir.boundary_handle,
                                    boundary=ir.site_boundary,
                                    area_m2=site.area,
                                    north=ir.north,
                                ),
                            )
                    else:
                        for j, p in enumerate(paths):
                            sheet = pages if len(paths) == 1 else pages[j : j + 1]
                            if not valid:
                                if cap == "text":
                                    verify(candidate, ir, src, design, item)
                                    write(p, candidate.read_text("utf8"))
                                elif cap in ("cad", "dwg"):
                                    d, _ = geometry(ir, src)
                                    base = p.with_suffix(".dxf")
                                    draw(d, ir, base, src)
                                    preview(d, p.with_suffix(".svg"))
                                    if cap == "dwg":
                                        with tempfile.TemporaryDirectory(
                                            dir=p.parent
                                        ) as folder:
                                            tmp = Path(folder) / "result.dwg"
                                            s["conversion"] = roundtrip(base, tmp)
                                            tmp.replace(p)
                                elif cap == "vector":
                                    vector(ir, item, p)
                                elif cap == "scene":
                                    blender("build", design, p)
                                elif cap == "render":
                                    blender(
                                        "render",
                                        design,
                                        W / "models/site.blend",
                                        item.views[j],
                                        p,
                                    )
                                elif cap == "board":
                                    board(item.name, sheet, p, j)
                                else:
                                    raise ValueError("不支持的执行器")
                            s["status"] = "VALIDATING"
                            verify(p, ir, src, design, item, len(sheet))
                            if cap == "board":
                                layout = read(p.with_suffix(".layout.json"))
                                require(
                                    [(x["page"], x["sha256"]) for x in layout]
                                    == [
                                        (n, digest(q))
                                        for n, group in enumerate(sheet, 1)
                                        for _, q in group
                                    ],
                                    "版面证据不一致",
                                )
                    s.update(status="PASSED", outputs=hashes(evidence), exit_code=0)
                    break
                except Exception as e:
                    blocked = isinstance(e, FileNotFoundError)
                    s.update(
                        status="BLOCKED" if blocked else "FAILED",
                        error=str(e),
                        exit_code=3 if blocked else 4,
                    )
                    event(k)
                    if blocked or isinstance(e, ValueError):
                        break
        s["seconds"] = round(time.monotonic() - before, 3)
        if not inspect_only:
            event(k)
            write(statepath, state)
    if not inspect_only:
        write(W / "plan.json", list(tasks.values()))
    state = {k: state[k] for k in tasks}
    if mode == "ready":
        return {
            k: tasks[k] for k, v in state.items() if v["status"] in ("READY", "STALE")
        }
    if mode == "status":
        return state
    require(sources == inventory(), "原始文件变化")
    token = key(
        [
            c.model_dump(),
            {k: [v["fingerprint"], v["outputs"]] for k, v in state.items()},
        ]
    )
    review = read(W / "review.json") if (W / "review.json").exists() else {}
    reviewed = review.get("fingerprint") == token and bool(
        str(review.get("reviewer") or "").strip()
    )
    gaps = c.unresolved.copy()
    if (W / "inventory.json").exists():
        gaps.extend(
            "输入解析失败 " + r["file"]
            for r in read(W / "inventory.json")
            if r.get("error") and any(a["sha256"] == r["sha256"] for a in sources)
        )
    drawing_hashes = [
        v
        for k, t in tasks.items()
        if k in items and items[k].kind == "drawing"
        for name, v in state[k]["outputs"].items()
        if not name.endswith(".json")
    ]
    if len(set(drawing_hashes)) != len(drawing_hashes):
        gaps.append("图件重复，不能按多张计数")
    if ir and ir.north is None:
        gaps.append("北向未核实")
    files = {}
    for k, i in items.items():
        if i.kind == "file" and k in tasks:
            if not i.filenames:
                gaps.append(k + " 缺正式命名")
            if state[k]["status"] == "PASSED":
                for name, p in zip(i.filenames, tasks[k]["expected_outputs"]):
                    require(
                        name.casefold() not in {a.casefold() for a in files}, "重名"
                    )
                    files[name] = Path(p)
        if i.kind == "board" and not any(
            a.subtype == "board_pdf" for a in items.values()
        ):
            gaps.append("缺展板封装")
    if pages:
        for k, i in items.items():
            if (
                i.kind in ("drawing", "text")
                and i.required
                and k in tasks
                and not i.pages
            ):
                gaps.append(k + " 缺展板位置")
    if not files:
        gaps.append("无可归档文件")
    if len(set(hashes(files.values()).values())) != len(files):
        gaps.append("重复成果")
    rules = []
    for r in c.acceptance_rules:
        ids = [
            k
            for k, t in tasks.items()
            if any(r.id in items[i].validation_rule_ids for i in t["deliverable_ids"])
        ]
        note = review.get("evidence", {}).get(r.id) if reviewed else None
        if not ids and any(
            i.kind == "board" and r.id in i.validation_rule_ids for i in items.values()
        ):
            ids = [k for k, t in tasks.items() if t["operation"] == "board"]
        status = (
            "BLOCKED"
            if any(state[k]["status"] != "PASSED" for k in ids)
            else "PASS"
            if isinstance(note, str) and note.strip()
            else "NEEDS_REVIEW"
        )
        rules.append(
            dict(
                **r.model_dump(),
                target_artifact_ids=ids,
                status=status,
                observed=note,
                evidence_paths=[p for k in ids for p in state[k]["outputs"]],
            )
        )
    failed = any(v["status"] != "PASSED" for v in state.values())
    verdict = (
        (
            "PARTIAL"
            if any(v["status"] == "PASSED" for v in state.values())
            else "BLOCKED"
        )
        if gaps or failed
        else "NEEDS_REVIEW"
        if any(r["status"] != "PASS" for r in rules)
        else "PASS"
    )
    data = dict(
        status=verdict,
        fingerprint=token,
        unresolved=gaps,
        tasks=state,
        rules=rules,
        totals=c.totals,
        assumptions=c.assumptions,
        actual={
            k: len(tasks[k]["expected_outputs"]) if v["status"] == "PASSED" else 0
            for k, v in state.items()
        },
        artifacts={
            k: [
                dict(path=p, sha256=v["outputs"][p], bytes=Path(p).stat().st_size)
                for p in tasks[k]["expected_outputs"]
            ]
            for k, v in state.items()
            if v["status"] == "PASSED"
        },
        files={
            name: dict(path=str(p), bytes=p.stat().st_size, sha256=digest(p))
            for name, p in files.items()
        },
    )
    write("reports/validation.json", data)
    write(
        "reports/验收报告.md",
        "\n".join(
            [
                "# " + verdict,
                "详见 [交付清单](交付清单.md) 与 [逐项证据](validation.json)",
                "## 阻塞与待核",
                *gaps,
                *[
                    f"- {k} {v['status']} · {v['error']} · 实际 {data['actual'][k]}"
                    for k, v in state.items()
                ],
                "## 规则",
                *[f"- {r['id']} {r['expected']} · {r['status']}" for r in rules],
            ]
        ),
    )
    if mode == "package" and verdict == "PASS":
        dest = Path("output") / token[:16]
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir="output") as tmp:
                folder = Path(tmp) / "final"
                folder.mkdir()
                for name, p in files.items():
                    shutil.copyfile(p, folder / name)
                    require(
                        digest(folder / name) == data["files"][name]["sha256"],
                        "归档校验失败",
                    )
                folder.rename(dest)
        require(
            hashes(dest.iterdir())
            == {str(dest / name): digest(p) for name, p in files.items()},
            "已有归档冲突",
        )
        data["output"] = str(dest)
    return data
