import os
import shutil
import subprocess
from pathlib import Path

from .data import Style, read, save
from .geometry import base, facade
from .delivery import Brief, choose
from math import hypot

backend = Path(__file__).with_name("backend.py")


def blender():
    if os.getenv("AUTODESIGN_HOME"):
        from .runtime import resolve_blender

        return resolve_blender(Path(os.environ["AUTODESIGN_HOME"]))
    return (
        os.getenv("BLENDER")
        or shutil.which("blender")
        or str(Path(".tools/Blender.app/Contents/MacOS/Blender").resolve())
    )


def execute(w, job):
    save(w / "job.json", job)
    with (w / "blender.log").open("a") as log:
        subprocess.run(
            [
                blender(),
                "-b",
                "-t",
                "6",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(backend),
                "--",
                str(w / "job.json"),
            ],
            stdout=log,
            stderr=log,
            timeout=3600,
            check=True,
        )


def view(pos, target, **kw):
    return dict(pos=pos, target=target, size=[960, 640], samples=5, **kw)


def scene(b, w):
    paper_y_down = any("mm_per_pt" in e and "origin_pt" in e for e in b.evidence)
    style = Style.model_validate(read(w.parent / "input/style.json"))
    save(w / "design/style.json", style.model_dump())
    palette = dict(
        white="F3F2EF",
        floor="DBBB91",
        oak="BD885B",
        glass="839DAC",
        linen="FAF2E1",
        sofa="C8BBA5",
        green="60804A",
        ceramic="F6F4F1",
        stone="B7B3AA",
        ground="A6A99B",
        wall=style.wall,
        trim=style.trim,
        accent=style.accent,
    )
    W, D = [n / 1000 for n in b.floors[0].size]
    H = sum(f.height for f in b.floors) / 1000
    x, y, z = W / 2, D / 2, H * 0.48
    t = [x, y, z]
    front = view([x, -max(W, H) * 1.48, z * 1.45], [x, 0, z])
    rear = view([x, D + W * 1.6, z * 2.5], [x, D * 0.75, z])
    angle = view([x + W * 1.52, -W * 1.4, H * 1.32], [x, D * 0.33, z])
    views = dict(
        front=front,
        rear=rear,
        left=view([-D * 1.34, y, H], t),
        right=view([W + D * 1.34, y, H], t),
        aerial=view([-D, -D * 0.57, D * 1.45], t),
        night=dict(angle, night=True),
    )
    for label, pos, length in [
        ("front", [x, -40, z], W),
        ("rear", [x, D + 40, z], W),
        ("left", [-40, y, z], D),
        ("right", [W + 40, y, z], D),
    ]:
        views["elevation_" + label] = view(pos, t, ortho=max(length * 1.24, H * 1.9))
    views["approach"] = dict(angle)
    lights = []
    for f in b.floors:
        Z = f.elevation / 1000
        a, c = [v / 2000 for v in f.size]
        lower = next((st.lower for st in b.stairs if st.upper == f.id), None)
        for mode in ("plan", "axon"):
            flat = mode == "plan"
            dx, dy, dz = (0, -0.14, 1) if flat else (0.65, -1, 1.45)
            if paper_y_down:
                dy = -dy
            length = hypot(dx, dy)
            sine = dz / hypot(length, dz)
            cosine = length / hypot(length, dz)
            width = 2 * (a * abs(dy) + c * abs(dx)) / length
            depth = 2 * (a * abs(dx) + c * abs(dy)) / length * sine + cosine * 2.6
            ratio = max(0.72, min(1.5, width / depth))
            scale = max(width / min(1, ratio), depth * max(1, ratio)) * (
                1.26 if flat else 1.12
            )
            target = [a, c, Z + 0.75]
            views[mode + "_" + f.id] = view(
                [a + dx * 25, c + dy * 25, target[2] + dz * 25],
                target,
                ortho=scale,
                cut=f.id,
                paper_y_down=paper_y_down,
                mode=mode,
                lower=lower,
                ratio=ratio,
                level=Z,
                exposure=-0.55,
            )
        for name, low, u, r, d in f.spaces:
            low, u, r, d = [v / 1000 for v in (low, u, r, d)]
            m, n = (low + r) / 2, (u + d) / 2
            if name not in ("garage", "garden"):
                lights.append([m, n, Z + f.height / 1000 - 0.34, (r - low) * (d - u)])

            def camera(flip):
                return view(
                    [
                        r - 0.32 if flip else low + 0.32,
                        d - 0.35 if flip else u + 0.35,
                        Z + 1.58,
                    ],
                    [m, n, Z + 1.05],
                    lens=18,
                )

            views["room_" + name] = camera(True)
            if name.startswith(("living", "master", "kitchen")):
                views["detail_" + name] = camera(False)
    solid = base(b)
    ground = [["site", "terrain", "ground", -60000, -60000, -300, 60000, 60000, -155]]
    tasks = {
        "base": dict(
            build=solid,
            verify=True,
            views={f"white/{k}.png": v for k, v in list(views.items())[:4]},
        )
    }
    for v in style.variants:
        parts = facade(b, v)
        save(w / f"design/facade/{v.id}.json", dict(**v.model_dump(), parts=parts))
        tasks[v.id] = dict(
            build=solid + parts + ground,
            views={
                f"candidates/{v.id}_{k}.png": im
                for k, im in dict(front=front, rear=rear, angle=angle).items()
            },
        )
    return (
        dict(
            paper_y_down=paper_y_down,
            palette=palette,
            lights=lights,
            # Keep the opening camera aligned with the sheet. The entrance
            # photograph remains a separate physical view from the front.
            default=view([x + W * 1.52, D + W * 1.4, H * 1.32], [x, D * 0.67, z])
            if paper_y_down
            else angle,
            tasks=tasks,
        ),
        views,
        style,
    )


def compose(w, b, variant=None, preset="preview", full=False):
    from .geometry import furnish, layout_rooms

    job, views, style = scene(b, w)
    views = {k: dict(v) for k, v in views.items()}
    chosen = variant or style.selected
    if chosen not in ("V01", "V02", "V03"):
        raise ValueError("variant")
    inputs = w.parent / "input"
    layout, issues = layout_rooms(
        b,
        read(inputs / "furniture.json") if (inputs / "furniture.json").exists() else {},
    )
    parts, interior = furnish(b, layout)
    interior.issues.extend(issues)
    save(w / "design/interior.json", interior.model_dump())
    save(
        w / "design/facade/selected.json",
        dict(id=chosen, reason=style.reason if not variant else "CLI override"),
    )
    for key, val in (
        read(inputs / "cameras.json").items()
        if (inputs / "cameras.json").exists()
        else []
    ):
        if key not in views or set(val) - {"pos", "target", "lens"}:
            raise ValueError("camera")
        views[key].update(val)
    if not full:
        brief = w.parent / "brief.json"
        views = choose(
            b, views, Brief.model_validate(read(brief)) if brief.exists() else Brief()
        )
        for t in job["tasks"].values():
            t["views"] = {}
    for key, v in views.items():
        if key.startswith(("room_", "detail_")) and key not in (
            "room_garage",
            "room_garden",
        ):
            v["exposure"] = -1.6 if key.startswith("room_hall") else -3.2

        if key == "night":
            v["exposure"] = 1.9
    quality(views, preset)
    job["tasks"]["house"] = dict(
        build=job["tasks"][chosen]["build"] + parts,
        verify=True,
        views={f"renders/{k}.png": v for k, v in views.items()},
    )
    for name, v in views.items():
        if not name.startswith(("room_", "detail_")):
            continue
        x, y, z = [value * 1000 for value in v["pos"]]
        if any(
            a < x < A and c < y < C and h < z < H
            for _, _, _, a, c, h, A, C, H in job["tasks"]["house"]["build"]
        ):
            raise ValueError(f"camera inside mesh {name}")
    from .check import check_orientation

    check_orientation(job, b.model_dump())
    save(w / "design/render_plan.json", views)
    return job


def quality(views, preset):
    edge, samples = {"preview": (960, 5), "standard": (2560, 7), "high": (3840, 48)}[
        preset
    ]
    for v in views.values():
        ratio = v.get("ratio", 1.5)
        v.update(
            size=[round(edge * min(1, ratio)), round(edge / max(1, ratio))],
            samples=samples,
        )


def concept_scene(w, c, preset, full=False):
    from .concepts import geometry, palette, DOMAINS, OBJECTS

    parts, zones, focus = geometry(c)
    domain = c.domain
    label, plan, subject = DOMAINS[domain]
    W, D, H = [v / 1000 for v in c.size]
    scale = max(W, D, H)
    center = [W / 2, D / 2, H / 2]
    obj = domain in OBJECTS

    def ortho(name, delta, width, height, t=center):
        ratio = max(0.72, min(1.5, width / height))
        size = max(width / min(1, ratio), height * max(1, ratio))
        return view(
            [a + v * scale * 3 for a, v in zip(t, delta)],
            t,
            ortho=size * 1.26,
            ratio=ratio,
            cut="S",
            level=0,
            lower=None,
            mode="object",
            caption=name,
            exposure=-0.35,
        )

    def angle(name, slope):
        dx, dy = 0.58, 1
        length = hypot(dx, dy)
        return ortho(
            name,
            [dx, -dy, slope],
            (W * dy + D * dx) / length,
            ((W * dx + D * dy) * slope / length + H * length) / hypot(length, slope),
        )

    if c.modules:
        subject = zones[0][0].rstrip("0123456789") if not c.focus else label
    x, y, z, span = [v / 1000 for v in focus]
    views = dict(
        layout=dict(ortho(plan, [0, -0.00001, 1], W, D), mode="plan"),
        axon=angle(label + "轴测", 1.38),
        hero=angle(label + "主视图", 0.46 if obj else 0.79),
        front=ortho(label + "正视", [0, -1, 0], W, H),
        side=ortho(label + "侧视", [1, 0, 0], D, H),
        detail=ortho(subject + "细节", [0.27, -1, 0.58], span, 0.8 * span, [x, y, z]),
    )
    views["night"] = dict(
        views["hero"], caption=label + "夜景", night=True, exposure=0.35
    )
    defaults = (
        ["hero", "front", "side", "detail"] if obj else ["layout", "axon", "detail"]
    )
    if c.kind in ("lamp", "bottle") and W == D and not c.components:
        defaults.remove("side")
    if not obj and len(zones) > 1:
        defaults.insert(2, "hero")
    if domain == "landscape":
        defaults.append("night")
    if not c.views and c.limit:
        defaults = defaults[: c.limit]
    chosen = list(views) if full else list(dict.fromkeys(c.views or defaults))
    if c.limit and len(chosen) > c.limit:
        raise ValueError(f"清单需 {len(chosen)} 张，超过上限 {c.limit}，请指定 views")
    selected = {k: views[k] for k in chosen}
    quality(selected, preset)
    lights = [[W * 0.35, D * 0.3, H + scale * 0.42, scale * scale * 0.48]]
    if not obj:
        lights.extend(
            [[(a + A) / 2000, (b + B) / 2000, H + 1.2, 1.2] for _, a, b, A, B in zones]
        )
    envelope = dict(
        project_id=c.project_id,
        domain=domain,
        assumptions=c.assumptions,
        floors=[dict(id="S", size=c.size[:2], height=c.size[2], spaces=zones)],
    )
    save(w / "design/building.json", envelope)
    save(
        w / "design/interior.json",
        dict(items=parts, issues=["概念布局，需复核构造、通行或制造要求"]),
    )
    save(w / "design/render_plan.json", selected)
    save(w / "design/facade/selected.json", dict(id=domain))
    return dict(
        domain=domain,
        label=label,
        palette=palette(c),
        lights=lights,
        default=views["hero"],
        tasks={
            "base": dict(build=parts if obj else parts[:1], verify=True, views={}),
            "house": dict(
                build=parts,
                verify=True,
                views={f"renders/{k}.png": v for k, v in selected.items()},
            ),
        },
    )
