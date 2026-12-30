from graphlib import TopologicalSorter

from .io import ROOT, W, read, require, write
from .models import Contract


def contract():
    c = Contract.model_validate(read(W / "contract.json"))
    return c


def registry():
    caps = {}
    for path in sorted((ROOT / "capabilities").glob("*.json")):
        for m in read(path):
            require(
                m["id"] not in caps
                and m["handler"]
                in [
                    "agent",
                    "cli:cad",
                    "cli:dwg",
                    "cli:vector",
                    "cli:scene",
                    "cli:render",
                    "cli:board",
                ],
                "未注册或重复 handler",
            )
            m["operation"] = (
                m["handler"].removeprefix("cli:")
                if m["handler"] != "agent"
                else ("design" if m["id"] == "design" else "text")
            )
            require(
                m["output_schema"]
                == {
                    "cad": "dxf",
                    "dwg": "dwg",
                    "vector": "svg",
                    "render": "png",
                    "board": "pdf",
                    "scene": "blend",
                    "text": "txt",
                    "design": "json",
                }[m["operation"]],
                "handler 格式不符",
            )
            caps[m["id"]] = m
    return caps


def plan(c):
    caps = registry()
    items = {i.id: i for i in c.deliverables}
    deps = {k: [] for k in items}
    shared = {
        r.child: r.parent
        for r in c.relations
        if r.type in ("contains", "one_of")
        and items[r.parent].kind == items[r.child].kind
    }

    def owner(k):
        while k in shared:
            k = shared[k]
        return k

    for r in c.relations:
        if r.type in ("depends_on", "embedded_in"):
            if items[r.child].kind not in ("content", "board"):
                deps[owner(r.parent)].append(owner(r.child))
    tasks = {}

    def add(k, cap, paths, needs):
        m = caps.get(cap, {})
        tasks[k] = dict(
            id=k,
            deliverable_ids=[k] if k in items else [],
            dependencies=sorted(set(needs)),
            required_inputs=m.get("requires", []),
            handler_type=m.get("handler", "blocked"),
            capability_id=cap,
            operation=m.get("operation"),
            expected_outputs=paths,
            timeout=300,
            retry_policy=2,
            validator_ids=m.get("validators", []),
            version=m.get("version"),
        )

    for k, i in items.items():
        if k in shared or i.kind in ("board", "content"):
            continue
        cap = next(
            (
                a
                for a, m in caps.items()
                if m["domain"] in (c.project.domain, "common")
                and i.subtype in m["provides"]
                and m["output_schema"] == i.formats.target
            ),
            None,
        )
        n = i.quantity.target
        paths = []
        if n and cap:
            paths = [
                f"workspace/results/{k}/{j + 1}.{i.formats.target}" for j in range(n)
            ]
            op = caps[cap]["operation"]
            if op in ("scene", "design") or (op == "text" and n != 1):
                cap = None
            elif op == "board":
                pages = sum(
                    x.quantity.target or 0 for x in items.values() if x.kind == "board"
                )
                if (
                    n not in [1, pages]
                    or not pages
                    or any(
                        x.dimensions != "A0"
                        for x in items.values()
                        if x.kind == "board"
                    )
                ):
                    cap = None
                deps[k].extend(
                    owner(a)
                    for a, x in items.items()
                    if x.pages and x.kind not in ("content", "board")
                )
            elif op == "render":
                if len(i.views) != n:
                    cap = None
                else:
                    add("SCENE", "scene", ["workspace/models/site.blend"], ["DESIGN"])
                    deps[k].append("SCENE")
            elif op != "text":
                deps[k].append("DESIGN")
                if n != 1:
                    cap = None
        else:
            cap = None
        add(k, cap, paths, deps[k])
    for child in shared:
        if owner(child) in tasks:
            tasks[owner(child)]["deliverable_ids"].append(child)
    if any("DESIGN" in t["dependencies"] for t in tasks.values()):
        add("DESIGN", "design", ["workspace/design/design.json"], [])
    for t in tasks.values():
        for k in t["dependencies"]:
            require(k in tasks, "缺少可执行前置项 " + k)
    order = list(
        TopologicalSorter(
            {k: t["dependencies"] for k, t in tasks.items()}
        ).static_order()
    )
    return {k: tasks[k] for k in order}


def report(c, tasks):
    lines = [
        "# 交付清单 · " + c.project.theme,
        c.project.domain
        + " "
        + str(c.project.area or "面积待核")
        + " "
        + str(c.project.units or ""),
        *c.project.constraints,
        "## 数量（原文确数 / 下限 / 上限 / 计划）",
    ]
    if (W / "preflight.json").exists():
        health = read(W / "preflight.json")
        lines.insert(
            1,
            "预检 · "
            + " / ".join(
                f"{k} {health[k]['status']}"
                for k in ("pdf", "dwg", "blender")
                if k in health
            ),
        )
    for k, t in c.totals.items():
        lines.append(
            k
            + " · "
            + " / ".join(
                str(t[a]) if t[a] is not None else "未定"
                for a in ("exact", "min", "max", "target")
            )
        )
    lines += [
        "## 逐项清单",
        "项目 | 原文范围 | 计划 | 格式选择 | 版面 | 来源 | 能力",
        "---|---|---|---|---|---|---",
    ]
    for i in c.deliverables:
        q = i.quantity
        lines.append(
            f"{i.id} {i.name} | {q.min if q.min is not None else '?'} 至 {q.max if q.max is not None else '?'} ({q.source}) | {q.target or '待定'} ({i.target_source}) | {'/'.join(i.formats.allowed)} → {i.formats.target or '待定'} {i.dimensions or ''} | {i.pages} | {','.join(i.requirements)} | {tasks.get(i.id, {}).get('capability_id', '内容复核') or 'BLOCKED_CAPABILITY'}"
        )
    lines += ["", "## 证据与验收"] + [
        f"- {r.id} {r.text} · {r.file} {r.locator}「{r.quote}」{r.source} {r.confidence} {r.uncertainty or ''}"
        for r in c.requirements
    ]
    lines += [
        f"- {a.id} {a.requirement_id} {a.method} · {a.expected}"
        for a in c.acceptance_rules
    ]
    lines += [
        "## 规划假设",
        *c.assumptions,
        "## 待补充",
        *c.unresolved,
        "## 关系",
        *[f"{r.parent} {r.type} {r.child}" for r in c.relations],
    ]
    write("reports/交付清单.md", "\n".join(lines))
    write(W / "plan.json", list(tasks.values()))
    write(
        W / "decisions.json",
        dict(
            assumptions=c.assumptions,
            layout="A0 portrait" if "board" in c.totals else None,
            render="Cycles CPU 2400x1650 perspective or 1600x1100 seed 42"
            if any(t["capability_id"] == "render" for t in tasks.values())
            else None,
        ),
    )
    return c.totals
