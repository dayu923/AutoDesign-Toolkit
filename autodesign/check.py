import hashlib
import json

import pymupdf
from PIL import Image, ImageStat

from .data import digest, read, save


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def check_orientation(job, building):
    if job.get("domain"):
        return
    paper = any(
        "mm_per_pt" in ref and "origin_pt" in ref
        for ref in building.get("evidence", [])
    )
    if job.get("paper_y_down", False) != paper:
        raise ValueError("工程方向与图纸来源不符，请重新 run")
    for task in job["tasks"].values():
        for v in task.get("views", {}).values():
            if v.get("mode") not in ("plan", "axon"):
                continue
            _, y, z = v["pos"]
            _, ty, tz = v["target"]
            if (
                v.get("paper_y_down", False) != paper
                or not z > tz
                or not (y > ty if paper else y < ty)
            ):
                raise ValueError("平面或轴测相机方向与图纸不符，请检查 cameras.json")


def model_ok(parts, check, paper_y_down=False):
    for fmt in ["blend", "glb"]:
        actual = check[fmt]
        if len(actual) != len(parts):
            return False
        for i, (floor, kind, mat, x, y, z, X, Y, Z) in enumerate(parts):
            expect = [
                (x + X) / 2,
                (-1 if paper_y_down else 1) * (y + Y) / 2,
                (z + Z) / 2,
                X - x,
                Y - y,
                Z - z,
                1,
            ]
            values = actual.get(f"{i:04}_{floor}_{kind}", [])
            if len(values) != 7 or any(
                abs(u - v) > 0.51 for u, v in zip(expect, values)
            ):
                return False
    return True


def image_ok(path, v, scene):
    try:
        meta = read(path.with_suffix(".json"))
        with Image.open(path) as im:
            im.load()
            gray = ImageStat.Stat(im.convert("L"))
            return (
                im.format == "PNG"
                and list(im.size) == v["size"]
                and 4 < gray.mean[0] < 251
                and gray.stddev[0] > 3
                and meta["view"] == v
                and meta["scene"] == scene
            )
    except (OSError, ValueError, KeyError):
        return False


def book(w, job):
    images = list(job["sheets"].values())
    conflict = stair_conflicts(job["tasks"]["base"]["build"])
    selected = read(w / "design/facade/selected.json")["id"]
    with pymupdf.open() as doc:
        for i, path in enumerate(images):
            with Image.open(w / path) as im:
                h = round(736 * im.height / im.width) + 105
            page = doc.new_page(width=800, height=h)
            page.draw_rect(page.rect, fill=(0.96, 0.95, 0.92), color=None)
            page.insert_text(
                (35, 32),
                "AUTO DESIGN    /    " + path.split("/")[1][:-4],
                fontname="china-s",
                fontsize=14,
            )
            if conflict:
                page.insert_text(
                    (450, h - 25),
                    "STAIR / WALL CONFLICT    -    REVIEW REQUIRED",
                    fontsize=10,
                    color=(0.7, 0.17, 0.1),
                )
            page.insert_text((710, 32), f"{i + 1:02d} / {len(images)}")
            page.insert_image((32, 48, 768, h - 57), filename=str(w / path))
            page.insert_text(
                (34, h - 25),
                "CONCEPT STUDY    /    "
                + (
                    path.split("/")[1][:3]
                    if path.startswith("candidates/")
                    else selected
                )
                + "    /    NOT FOR CONSTRUCTION",
                fontsize=10,
            )
        doc.save(w / "proposal.pdf", garbage=4, deflate=True)


def audit(w, job, state, inputs):
    rows = []

    def record(k, p, expected, observed):
        rows.append(
            dict(
                id=len(rows) + 1,
                requirement_id=k,
                expected=expected,
                observed=observed,
                status="PASS" if observed == expected else "FAIL",
                evidence=[p],
            )
        )

    seen = set()
    for file, h in inputs.items():
        record("original", file, h, digest(w.parent / "input" / file))
    solid = job["tasks"]["base"]["build"]
    building = read(w / "design/building.json")
    check_orientation(job, building)
    if job.get("domain"):
        from .concepts import Concept, geometry, OBJECTS

        c = Concept.model_validate(read(w.parent / "brief.json"))
        expected, zones, _ = geometry(c)
        record(
            "brief geometry",
            c.domain,
            fingerprint(expected),
            fingerprint(job["tasks"]["house"]["build"]),
        )
        record(
            "base projection",
            c.domain,
            expected if c.domain in OBJECTS else expected[:1],
            solid,
        )
        record(
            "layout",
            c.domain,
            fingerprint(zones),
            fingerprint(building["floors"][0]["spaces"]),
        )
        conflicts = []
    else:
        record(
            "wall slab projection and opening hosts",
            "design/building.json",
            True,
            check_projection(building, solid),
        )
        conflicts = stair_conflicts(solid)
        rows.append(
            dict(
                id=len(rows) + 1,
                requirement_id="stair clearance",
                expected=[],
                observed=conflicts,
                status="BLOCKED" if conflicts else "NEEDS_REVIEW",
                evidence=["models/base.check.json", "design/building.json"],
            )
        )
    for name, t in job["tasks"].items():
        path = w / "models" / name
        record(
            "base geometry",
            name,
            fingerprint(solid),
            fingerprint(t["build"][: len(solid)]),
        )
        if t.get("verify"):
            try:
                ok = model_ok(
                    t["build"],
                    read(path.with_suffix(".check.json")),
                    job.get("paper_y_down", False),
                )
            except (KeyError, OSError, ValueError):
                ok = False
            record("mesh bounds and materials", name, True, ok)
        for ext in [".blend", ".glb"] if t.get("verify") else [".blend"]:
            file = path.with_suffix(ext)
            record(
                "model hash",
                file.name,
                state.get(file.name, "missing"),
                digest(file) if file.exists() else None,
            )
        scene = state.get(name + ".blend")
        for file, v in t["views"].items():
            p = w / file
            ok = image_ok(p, v, scene)
            if ok:
                h = digest(p)
                ok = h not in seen and h == state.get(file)
                seen.add(h)
            record("unique decoded view", file, True, ok)
    sheets = job.get("sheets", {})
    for file, path in sheets.items():
        try:
            with Image.open(w / path) as im:
                im.load()
                ok = list(im.size) == job["tasks"]["house"]["views"][file][
                    "size"
                ] and digest(w / path) == state.get(path)
        except (OSError, ValueError):
            ok = False
        record("selected image", path, True, ok)
    if job.get("pdf"):
        try:
            with pymupdf.open(w / "proposal.pdf") as doc:
                ok = (
                    len(doc) == len(sheets)
                    and all(len(page.get_images()) == 1 for page in doc)
                    and digest(w / "proposal.pdf") == state.get("proposal.pdf")
                )
        except (OSError, ValueError, RuntimeError):
            ok = False
        record("selected pages", "proposal.pdf", True, ok)
    report = dict(
        status="FAIL"
        if any(r["status"] == "FAIL" for r in rows)
        else ("BLOCKED" if conflicts else "NEEDS_REVIEW"),
        checks=rows,
        assumptions=read(w / "design/building.json")["assumptions"],
        issues=read(w / "design/interior.json")["issues"],
    )
    save(w.parent / "reports/validation.json", report)
    return report


def stair_conflicts(parts):
    conflicts = []
    for i, (_, kind, _, *a) in enumerate(parts):
        if kind != "stair":
            continue
        for j, (_, other, _, *b) in enumerate(parts):
            if not (other.startswith("wall") or other == "slab"):
                continue
            lo = [max(a[k], b[k]) for k in range(3)]
            hi = [min(a[k], b[k]) for k in range(3, 6)]
            if all(y - x > 0.5 for x, y in zip(lo, hi)):
                conflicts.append(dict(stair=i, obstacle=j, intersection_mm=lo + hi))
    return conflicts


def check_projection(building, parts):
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    for f in building["floors"]:
        level = [p for p in parts if p[0] == f["id"]]
        for kind, expected in [
            ("wall", unary_union([Polygon(w) for w in f["walls"]])),
            (
                "slab",
                box(0, 0, *f["size"]).difference(
                    unary_union([box(*r) for r in f["holes"]])
                ),
            ),
        ]:
            actual = unary_union(
                [
                    box(x, y, X, Y)
                    for _, k, _, x, y, z, X, Y, Z in level
                    if k.startswith(kind)
                ]
            )
            if actual.symmetric_difference(expected).area > 0.5:
                return False
        for i, (kind, x, y, X, Y) in enumerate(f["openings"]):
            if kind == "gate":
                continue
            if not any(
                p[1] == kind + str(i)
                and box(x, y, X, Y).covers(box(p[3], p[4], p[6], p[7]))
                for p in level
            ):
                return False
    return True


def preflight(building):
    from .geometry import base

    parts = base(building)
    conflicts = stair_conflicts(parts)
    for hit in conflicts:
        floor, _, _, *step = parts[hit["stair"]]
        host, kind, _, *bounds = parts[hit["obstacle"]]
        rises = {s.rise for s in building.stairs if s.lower == floor}
        level = next(f.elevation for f in building.floors if f.id == floor)
        hit.update(floor=floor, host_floor=host, kind=kind, host_top_mm=bounds[-1])
        if len(rises) == 1:
            hit.update(
                riser=round((step[-1] - level) / rises.pop()), tread_bottom_mm=step[2]
            )
        hit["review"] = (
            "核对梯底、墙顶标高与隔墙性质，再决定是否改墙线"
            if kind.startswith("wall")
            else "核对楼梯路径、楼板洞口与平台标高"
        )
    return dict(
        status="BLOCKED" if conflicts else "PASS",
        conflicts=conflicts,
        scope="楼梯与墙体、楼板几何相交检查，不含净高与结构审核",
    )


def mark_conflicts(root, b, report):
    """Mark a separate copy of the source plan using the inverse page transform."""
    source = next((root / "input").glob("*.pdf"), None)
    if not source or not b.evidence:
        return
    with pymupdf.open(source) as doc:
        marked = False
        for hit in report["conflicts"]:
            idx = next(i for i, f in enumerate(b.floors) if f.id == hit["host_floor"])
            if idx >= len(b.evidence):
                continue
            ref = b.evidence[idx]
            if ref.get("sha256") != digest(source):
                continue
            page = doc[ref["page"] - 1]
            x, y = ref["origin_pt"]
            scale = ref["mm_per_pt"]
            a, c, low, A, C, high = hit["intersection_mm"]
            rect = pymupdf.Rect(
                x + a / scale, y + c / scale, x + A / scale, y + C / scale
            )
            rect = rect * page.derotation_matrix
            red = (0.83, 0.16, 0.06)
            page.draw_rect(rect, color=red, fill=red, fill_opacity=0.42, width=1.3)
            page.draw_circle(
                rect.tl + (rect.br - rect.tl) * 0.5,
                max(rect.width, rect.height) * 0.68,
                color=red,
                width=1.5,
            )
            marked = True
        if not marked:
            return
        page = doc.new_page(width=700, height=800)
        page.insert_text(
            (45, 65), "平面复核  /  修订建议稿", fontsize=22, fontname="china-s"
        )
        page.insert_text(
            (45, 102),
            "红圈为推算的相交区。保留原始图纸与平面定位，以下尺寸均为模型值，单位毫米。",
            fontsize=12,
            fontname="china-s",
        )
        for i, hit in enumerate(report["conflicts"]):
            if i and i % 3 == 0:
                page = doc.new_page(width=700, height=800)
            a, c, z, A, C, Z = hit["intersection_mm"]
            kind = "墙体" if hit["kind"].startswith("wall") else "楼板"
            text = f"{hit['floor']}  第 {hit.get('riser', '?')} 级与 {hit['host_floor']} {kind}相交\n平面范围  X {a:g} 至 {A:g}    Y {c:g} 至 {C:g}\n相交标高 {z:g} 至 {Z:g}\n{kind}顶标高 {hit['host_top_mm']:g}，踏步底标高 {hit.get('tread_bottom_mm', z):g}。\n{hit['review']}。"
            if kind == "墙体":
                text += (
                    "\n若为非承重隔墙，可先评估保留墙线、墙顶随梯底收口的做法。"
                    "\n若须通高，先修订平面墙线，再复核室内净宽和通行空间。"
                )
            page.insert_text(
                (45, 155 + 195 * (i % 3)),
                text,
                fontsize=13,
                fontname="china-s",
                lineheight=1.6,
            )
        doc.save(root / "reports/平面复核建议.pdf", garbage=4, deflate=True)
