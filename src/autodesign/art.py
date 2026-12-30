import math
import re
import tempfile
from collections import Counter
from pathlib import Path

import pymupdf as pdf
from defusedxml import ElementTree as ET
from PIL import Image

from .analysis import vector as vector
from .io import ROOT, blender, cad, convert, digest, read, require, run, write


def restore_dimensions(d, objects):
    # LibreDWG skips unreferenced anonymous dimension blocks on DXF export.
    missing = {
        e["ownerhandle"][-1]: e["name"]
        for e in objects
        if e.get("entity") == "BLOCK"
        and e.get("name", "").startswith("*D")
        and e["name"] not in d.blocks
    }
    for owner, name in missing.items():
        block = d.blocks.new(name)
        for e in objects:
            typ = e.get("entity")
            if (
                not typ
                or typ in ("BLOCK", "ENDBLK")
                or e.get("ownerhandle", [None])[-1] != owner
            ):
                continue
            layer = d.entitydb.get(f"{e['layer'][-1]:X}")
            require(layer and layer.dxftype() == "LAYER", "缺标注图层")
            attr = {"layer": layer.dxf.name, "extrusion": e.get("extrusion", [0, 0, 1])}
            if typ == "LINE":
                entity = block.add_line(e["start"], e["end"], dxfattribs=attr)
            elif typ == "SOLID":
                entity = block.add_solid(
                    [e[f"corner{n}"] for n in range(1, 5)], dxfattribs=attr
                )
            elif typ == "POINT":
                entity = block.add_point((e["x"], e["y"], e["z"]), dxfattribs=attr)
            elif typ == "MTEXT":
                style = d.entitydb.get(f"{e['style'][-1]:X}")
                require(style and style.dxftype() == "STYLE", "缺文字样式")
                entity = block.add_mtext(
                    e["text"],
                    dxfattribs=dict(
                        **attr,
                        style=style.dxf.name,
                        insert=e["ins_pt"],
                        char_height=e["text_height"],
                        attachment_point=e["attachment"],
                        text_direction=e["x_axis_dir"],
                        width=e["rect_width"],
                    ),
                )
            else:
                raise ValueError("不支持恢复 " + typ)
            handle = f"{e['handle'][-1]:X}"
            require(d.entitydb.reset_handle(entity, handle), "标注句柄冲突 " + handle)
        require(len(block) > 0, "空标注块 " + name)


def restore_source_blocks(d, src):
    if src and src.suffix.lower() == ".dwg":
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "source.json"
            run(["dwgread", "-O", "JSON", "-o", raw, src.resolve()])
            restore_dimensions(d, read(raw)["OBJECTS"])


def draw(d, ir, path, src=None):
    restore_source_blocks(d, src)
    m = d.modelspace()
    s = ir.source_to_design_transform
    for name in ("AD-TEXT", "AD-DIM"):
        if name not in d.layers:
            d.layers.add(name)
    for e in ir.design_entities:
        if e.layer not in d.layers:
            d.layers.add(
                e.layer,
                color={
                    "plant": 3,
                    "path": 4,
                    "structure": 30,
                    "seat": 24,
                    "paving": 8,
                    "zone": 9,
                    "light": 2,
                }[e.type],
            )
        pts = [(x / s, y / s) for x, y in e.geometry]
        attr = {"layer": e.layer}
        if len(pts) == 1:
            m.add_circle(pts[0], e.radius / s, dxfattribs=attr)
        else:
            m.add_lwpolyline(pts, close=True, dxfattribs=attr)
        if e.type in ("seat", "light", "plant", "path"):
            m.add_text(
                e.stable_id, height=0.13 / s, dxfattribs={"layer": "AD-TEXT"}
            ).set_placement(pts[0])
    outline = [(x / s, y / s) for x, y in ir.site_boundary]
    for a, b in zip(outline, outline[1:] + outline[:1]):
        length = math.dist(a, b) * s
        if length < 1:
            continue
        angle = math.atan2(b[1] - a[1], b[0] - a[0])
        offset = (math.sin(angle) * 0.55 / s, -math.cos(angle) * 0.55 / s)
        u, v = [(x + offset[0], y + offset[1]) for x, y in (a, b)]
        attr = {"layer": "AD-DIM"}
        for start, end in [(a, u), (u, v), (v, b)]:
            m.add_line(start, end, dxfattribs=attr)
        m.add_text(
            f"{length:.2f}m",
            height=0.22 / s,
            rotation=math.degrees(angle) % 180,
            dxfattribs=attr,
        ).set_placement(((u[0] + v[0]) / 2, (u[1] + v[1]) / 2))
    x = min(a for a, b in outline)
    y = min(b for a, b in outline) - 2 / s
    m.add_line((x, y), (x + 5 / s, y), dxfattribs={"layer": "AD-DIM"})
    for n in range(6):
        m.add_line(
            (x + n / s, y), (x + n / s, y + 0.25 / s), dxfattribs={"layer": "AD-DIM"}
        )
    m.add_text(
        "0     1     2     3     4     5 m",
        height=0.21 / s,
        dxfattribs={"layer": "AD-TEXT"},
    ).set_placement((x, y - 0.4 / s))
    d.saveas(path)


def signature(d):
    def key(e):

        parts = [e.dxftype(), e.dxf.layer]
        for k in (
            "start",
            "end",
            "center",
            "radius",
            "insert",
            "name",
            "text",
            "height",
            "rotation",
            "xscale",
            "yscale",
            "zscale",
            "start_angle",
            "end_angle",
            "actual_measurement",
            "char_height",
            "attachment_point",
        ):
            if e.dxf.is_supported(k):
                v = getattr(e.dxf, k)
                parts.append(
                    (
                        k,
                        tuple(round(a, 5) for a in v)
                        if hasattr(v, "xyz")
                        else round(v, 5)
                        if isinstance(v, float)
                        else v,
                    )
                )
        if e.dxftype() == "DIMENSION":
            parts.extend([round(e.dxf.angle, 6), round(e.dxf.oblique_angle, 6)])
        if e.dxftype() == "LWPOLYLINE":
            parts.extend([e.closed, tuple(tuple(round(a, 5) for a in p) for p in e)])
        if e.dxftype() == "POLYLINE":
            parts.extend(
                [e.is_closed, tuple(tuple(round(a, 5) for a in p) for p in e.points())]
            )
        return tuple(parts)

    return (
        d.units,
        set(d.layers.entries),
        set(d.layout_names()),
        {(s.dxf.name, s.dxf.font) for s in d.styles},
        {
            b.name: Counter(key(e) for e in b)
            for b in d.blocks
            if b.name.lower() != "*model_space"
        },
        Counter(key(e) for e in d.modelspace()),
    )


def roundtrip(src, out):
    a, _ = cad(src)
    # LibreDWG 0.15 misreads R2018 embedded MTEXT column fields as entity coordinates.
    simplified = []
    for text in a.modelspace().query("MTEXT"):
        if text.has_columns:
            require(text.columns.count == 1, "多栏文字需要原生 DWG 后端")
            simplified.append(text.dxf.handle)
            text._columns = None
    with tempfile.TemporaryDirectory() as temp:
        if simplified:
            src = Path(temp) / "single-column.dxf"
            a.saveas(src)
        dims = [e for e in a.modelspace().query("DIMENSION") if e.dimtype == 0]
        helper = ROOT / ".venv/bin/autodesign-dwg"
        if dims and helper.is_file():
            parameters = [
                value
                for e in dims
                for value in (
                    e.dxf.handle,
                    str(math.radians(e.dxf.angle)),
                    str(math.radians(e.dxf.oblique_angle)),
                )
            ]
            log = run([helper, src.resolve(), out.resolve(), *parameters])
            log += " 线性标注回写 " + ",".join(e.dxf.handle for e in dims)
        else:
            log = convert(src, out)
    if simplified:
        log += " 单栏 MTEXT 兼容处理 " + ",".join(simplified)
    require(out.read_bytes()[:6] == b"AC1032", "DWG 版本不符")
    b, msg = cad(out)
    require(signature(a) == signature(b), "DWG 往返关键实体或图层不一致")
    return log + msg


A0 = (841 * 72 / 25.4, 1189 * 72 / 25.4)


def label(page, x, y, text, size):
    font = pdf.Font("china-s")
    require(
        font.text_length(text, fontsize=size) < page.rect.width - x - 45, "标题溢出"
    )
    page.insert_text(
        (x, y),
        text,
        fontname="cn",
        fontfile=None,
        fontsize=size,
        color=(0.09, 0.24, 0.22),
    )


def board(title, pages, path, offset=0):
    layout = []
    with pdf.open() as doc:
        for n, items in enumerate(pages, 1):
            require(items, "空白展板")
            page = doc.new_page(width=A0[0], height=A0[1])
            page.insert_font(fontname="cn", fontbuffer=pdf.Font("china-s").buffer)
            number = n + offset
            ink = (0.075, 0.206, 0.186)
            rust = (0.69, 0.29, 0.14)
            page.draw_rect(page.rect, fill=(0.98, 0.974, 0.951), color=None)
            page.draw_rect((0, 0, A0[0], 209), fill=ink, color=None)
            page.draw_rect((0, 0, 32, 209), fill=rust, color=None)
            require(
                pdf.Font("china-s").text_length(title, fontsize=65) < 1830, "标题过长"
            )
            page.insert_text(
                (76, 132), title, fontname="cn", fontsize=65, color=(1, 0.985, 0.925)
            )
            page.insert_text(
                (2130, 150),
                f"{number:02}",
                fontname="hebo",
                fontsize=128,
                color=(0.95, 0.72, 0.49),
            )
            page.insert_text(
                (80, 187),
                "LANDSCAPE   /   CONCEPT DESIGN",
                fontname="hebo",
                fontsize=18,
                color=(0.81, 0.88, 0.81),
            )
            page.draw_line(
                (80, A0[1] - 65), (A0[0] - 80, A0[1] - 65), color=ink, width=2
            )
            label(
                page,
                80,
                A0[1] - 28,
                "A0   /   841 × 1189 mm         概念方案   ·   待复核          |          图纸方向依底图坐标轴",
                20,
            )
            cols = (
                1
                if len(items) <= 3
                else 3
                if 10 <= len(items) <= 15
                else math.ceil(math.sqrt(len(items) * 0.72))
            )
            feature = (
                len(items) == 12
                and items[0][1].suffix == ".txt"
                and items[1][1].suffix == ".svg"
            )
            rows = 5 if feature else math.ceil(len(items) / cols)
            w = (A0[0] - 140) / cols
            h = (A0[1] - 345) / rows
            raster = [j for j, (_, p) in enumerate(items) if p.suffix == ".png"]
            spread = len(items) == 14 and len(raster) == 6
            if spread:
                leaders = raster[3:5]
                below = raster[:3] + [
                    j for j in range(14) if j not in leaders + raster[:3]
                ]
            if feature:
                side = raster[0] if raster else 2
                rest = [j for j in range(12) if j not in (0, 1, side)]
            order = (
                [1, side, 0] + rest
                if feature
                else leaders + below
                if spread
                else list(range(len(items)))
            )
            for j, (name, p) in enumerate(items):
                x = 80 + j % cols * w
                y = 270 + j // cols * h
                width, height = w, h
                if feature:
                    if j == 1:
                        width, height = 2 * w, 2 * h
                        x = 80
                        y = 270
                    elif j in (0, side):
                        x = 80 + 2 * w
                        y = 270 + (0 if j == side else 1) * h
                    else:
                        x = 80 + (rest.index(j) % 3) * w
                        y = 270 + (2 + rest.index(j) // 3) * h
                if spread:
                    if j in leaders:
                        width = w * 1.5
                        height = 842
                        x = 80 + leaders.index(j) * width
                        y = 270
                    else:
                        idx = below.index(j)
                        height = 545
                        x = 80 + idx % 3 * w
                        y = 1112 + idx // 3 * height
                r = pdf.Rect(x, y + 16, x + width - 31, y + height - 32)
                require(
                    r.height > 180
                    and pdf.Font("china-s").text_length(name, fontsize=26) < r.width,
                    "版面不足",
                )
                page.draw_rect(
                    pdf.Rect(x, y - 22, x + 9, y + 2),
                    fill=(0.68, 0.28, 0.16),
                    color=None,
                )
                page.draw_line(
                    (x + 18, y - 32), (r.x1, y - 32), color=(0.71, 0.73, 0.65), width=1
                )
                label(page, x + 22, y, name, 26)
                page.insert_text(
                    (r.x1 - 48, y),
                    f"{order.index(j) + 1:02}",
                    fontname="hebo",
                    fontsize=22,
                    color=rust,
                )
                if p.suffix in (".svg", ".png"):
                    ratio = 1200 / 860 if p.suffix == ".svg" else 1600 / 1100
                    width = min(r.width, r.height * ratio)
                    if p.suffix == ".png":
                        width = min(width, 1600 * 72 / 100)
                    r = pdf.Rect(r.x0, r.y0, r.x0 + width, r.y0 + width / ratio)
                if p.suffix == ".svg":
                    with (
                        pdf.open(p) as svg,
                        pdf.open(stream=svg.convert_to_pdf(), filetype="pdf") as v,
                    ):
                        page.show_pdf_page(r, v, 0)
                elif p.suffix == ".png":
                    with Image.open(p) as im:
                        require(
                            max(im.width / r.width, im.height / r.height) * 72 >= 100,
                            "有效分辨率不足 100 dpi",
                        )
                    page.insert_image(r, filename=str(p))
                elif p.suffix == ".txt":
                    require(
                        page.insert_textbox(
                            r,
                            p.read_text("utf8"),
                            fontname="cn",
                            fontsize=24,
                            lineheight=1.48,
                        )
                        >= 0,
                        "文字溢出",
                    )
                else:
                    raise ValueError("不支持上板格式")
                layout.append(
                    dict(
                        page=n,
                        board=n + offset,
                        rect=list(r),
                        file=str(p),
                        sha256=digest(p),
                    )
                )
        doc.subset_fonts()
        doc.save(path, deflate=True, garbage=4)
    write(path.with_suffix(".layout.json"), layout)


def check_pdf(p, pages, preview):
    with pdf.open(p) as doc:
        require(
            doc.is_pdf and len(doc) == pages and not doc.is_repaired,
            "PDF 损坏或页数错误",
        )
        for n, page in enumerate(doc):
            require(
                all(abs(a - b) < 0.5 for a, b in zip(sorted(page.rect[2:]), A0)),
                "非 A0",
            )
            require(page.get_text().strip() and page.get_fonts(), "缺字或字体")
            pix = page.get_pixmap(matrix=pdf.Matrix(0.45, 0.45))
            require(pix.color_topusage()[0] < 0.9995, "空白页")
            pix.save(preview / f"{p.stem}-{n + 1}.png")
            layout = p.with_suffix(".layout.json")
            if layout.exists():
                cells = [
                    pdf.Rect(row["rect"])
                    for row in read(layout)
                    if row["page"] == n + 1
                ]
                require(cells, "缺少版面位置")
                for j, rect in enumerate(cells):
                    require(
                        page.rect.contains(rect)
                        and not any(rect.intersects(other) for other in cells[:j]),
                        "版面越界或重叠",
                    )
                    tile = page.get_pixmap(clip=rect, matrix=pdf.Matrix(0.28, 0.28))
                    require(
                        tile.color_topusage()[0] < 0.995
                        or bool(page.get_text(clip=rect).strip()),
                        "图件位置空白",
                    )


def verify(path, ir, src, design, item, count=1):
    require(path.is_file() and path.stat().st_size, "缺文件 " + str(path))
    ext = path.suffix
    if ext in (".dwg", ".dxf"):
        d, _ = cad(path)
        with tempfile.TemporaryDirectory() as t:
            base, _ = cad(src)
            draw(base, ir, Path(t) / "expect.dxf", src)
            require(signature(d) == signature(base), "CAD 与 IR 或原图不一致")
    elif ext == ".png":
        with Image.open(path) as im:
            im.load()
            require(
                im.format == "PNG"
                and im.width >= 1600
                and im.height >= 1100
                and any(a != b for a, b in im.convert("RGB").getextrema()),
                "无效渲染",
            )
    elif ext == ".blend":
        blender("check", design, path)
    elif ext == ".pdf":
        check_pdf(path, count, path.parent)
    elif ext == ".svg":
        root = ET.parse(path).getroot()
        require(
            root.findall(".//{*}text")
            and any(
                ir.source_hash[:10] in (n.text or "")
                for n in root.findall(".//{*}text")
            ),
            "缺图纸来源",
        )
        with pdf.open(path) as svg:
            require(
                svg[0].get_pixmap(matrix=pdf.Matrix(0.25, 0.25)).color_topusage()[0]
                < 0.98,
                "空图",
            )
        require(
            root.tag.endswith("}svg")
            and len(root.findall(".//{*}polygon") + root.findall(".//{*}circle")) >= 2,
            "无图元",
        )
    elif ext == ".txt":
        require(
            len(re.findall("[一-鿿]", path.read_text("utf8")))
            >= max(item.min_chars, 1),
            "中文正文不足",
        )
    else:
        raise ValueError("无验证器")
