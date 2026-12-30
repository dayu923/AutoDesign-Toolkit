import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import ezdxf
import pymupdf as pdf
from defusedxml import ElementTree as ET
from PIL import Image
from shapely import Polygon

from .models import Design

ROOT = Path(__file__).resolve().parents[2]
W = Path("workspace")
B = ROOT / ".bpy" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def digest(p: Path):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dump(x):
    return json.dumps(x, ensure_ascii=False, indent=2, sort_keys=True)


def read(p):
    return json.loads(Path(p).read_text("utf8"))


def write(p, x):
    p = Path(p)
    p.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf8", dir=p.parent, delete=False
    ) as f:
        f.write(x if isinstance(x, str) else dump(x))
    os.replace(f.name, p)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def run(args, timeout=90):
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(args, stdout=log, stderr=log, start_new_session=True)
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)])
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
        log.seek(max(0, log.tell() - 4096))
        out = log.read().decode(errors="replace")
        require(proc.returncode == 0, out)
        return out


def blender(*args):
    script = Path(__file__).with_name("scene.py")
    cmd = (
        [B, script]
        if B.exists()
        else [
            shutil.which("blender")
            or "/Applications/Blender.app/Contents/MacOS/Blender",
            "-b",
            "-noaudio",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            script,
            "--",
        ]
    )
    return run([*cmd, *args], 300)


def convert(src, dst):
    dwg = dst.suffix == ".dwg"
    cmd = shutil.which("dxf2dwg" if dwg else "dwg2dxf")
    if not cmd:
        raise FileNotFoundError("安装 LibreDWG")
    if not dwg:
        with src.open("rb") as f:
            require(
                f.read(6)
                in [b"AC1032", b"AC1027", b"AC1024", b"AC1021", b"AC1018", b"AC1015"],
                "不支持的 DWG 文件头",
            )
    return run([cmd, "--as", "r2018", "-o", dst.resolve(), src.resolve()])


def cad(p):
    if p.suffix.lower() == ".dwg":
        with tempfile.TemporaryDirectory() as t:
            q = Path(t) / "base.dxf"
            log = convert(p, q)
            return ezdxf.readfile(q), log
    return ezdxf.readfile(p), ""


def summary(d):
    m = d.modelspace()
    candidates = []
    for e in m.query("LWPOLYLINE POLYLINE"):
        if e.is_closed and (e.dxftype() == "LWPOLYLINE" or e.is_2d_polyline):
            pts = (
                list(e.get_points("xy"))
                if e.dxftype() == "LWPOLYLINE"
                else [tuple(v.dxf.location)[:2] for v in e.vertices]
            )
            if len(pts) >= 3:
                candidates.append(
                    dict(
                        handle=e.dxf.handle,
                        layer=e.dxf.layer,
                        area_native=None if e.has_arc else Polygon(pts).area,
                        curved=e.has_arc,
                        vertices=pts if len(pts) <= 100 else None,
                        entity=e.dxftype(),
                    )
                )
    return dict(
        version=d.dxfversion,
        units=d.units,
        layers=[x.dxf.name for x in d.layers],
        layouts=d.layout_names(),
        inserts=[
            dict(name=e.dxf.name, handle=e.dxf.handle, transform=list(e.matrix44()))
            for e in m.query("INSERT")
        ],
        external=[b.name for b in d.blocks if b.block.is_xref],
        extents=[list(d.header[k]) for k in ("$EXTMIN", "$EXTMAX") if k in d.header],
        blocks=[b.name for b in d.blocks],
        fonts=[s.dxf.font for s in d.styles],
        entities=dict(Counter(e.dxftype() for e in m)),
        candidates=candidates,
    )


def inventory():
    return [
        dict(
            file=p.as_posix(), sha256=digest(p), type=p.suffix.lower()[1:] or "unknown"
        )
        for p in sorted(Path("input").rglob("*"))
        if p.is_file()
    ]


def inspect():
    result = []
    for src in inventory():
        p = Path(src["file"])
        typ = src["type"]
        out = W / "evidence" / src["sha256"]
        out.mkdir(parents=True, exist_ok=True)
        data = {}
        try:
            require(p.stat().st_size <= 256 * 1024**2, "超过 256 MiB")
            if typ in ["md", "txt"]:
                data["text"] = p.read_text("utf8")
            elif typ in ["dwg", "dxf"]:
                d, log = cad(p)
                data.update(summary(d), conversion=log)
                try:
                    preview(d, out / "base.svg")
                except Exception as exc:
                    data["preview_error"] = str(exc)
            elif typ == "pdf":
                with pdf.open(p) as doc:
                    require(
                        doc.is_pdf and 0 < len(doc) <= 150 and not doc.needs_pass,
                        "PDF 加密或页数超限",
                    )
                    for n, page in enumerate(doc, 1):
                        data[str(n)] = page.get_text()
                        scale = 1500 / max(page.rect.width, page.rect.height)
                        page.get_pixmap(matrix=pdf.Matrix(scale, scale)).save(
                            out / f"{n}.png"
                        )
            elif typ == "docx":
                with ZipFile(p) as z:
                    require(
                        sum(x.file_size for x in z.infolist()) < 128 * 1024**2,
                        "DOCX 展开超限",
                    )
                    tree = ET.fromstring(z.read("word/document.xml"))
                    data["paragraphs"] = [
                        "".join(v.text or "" for v in a.findall(".//{*}t"))
                        for a in tree.findall(".//{*}p")
                    ]
                    for n, s in enumerate(z.namelist()):
                        if s.startswith("word/media/") and not s.endswith("/"):
                            import io

                            with Image.open(io.BytesIO(z.read(s))) as im:
                                im.save(out / f"{n}.png")
            elif typ in ["png", "jpg", "jpeg", "webp"]:
                with Image.open(p) as im:
                    require(
                        im.format.lower() == ("jpeg" if typ == "jpg" else typ),
                        "图片格式不符",
                    )
                    data["size"] = im.size
                    im.thumbnail((2000, 2000))
                    im.save(out / "preview.png")
            else:
                data["unknown"] = True
        except Exception as e:
            data["error"] = str(e)
        write(out / "data.json", data)
        result.append({**src, "evidence": str(out), "error": data.get("error")})
    write(W / "inventory.json", result)
    return result


def geometry(ir: Design, src: Path):
    d, _ = cad(src)
    factor = {4: 0.001, 5: 0.01, 6: 1, 1: 0.0254, 2: 0.3048}.get(d.units)
    require(
        factor == ir.source_to_design_transform and digest(src) == ir.source_hash,
        "单位或底图不匹配",
    )
    boundary = d.entitydb.get(ir.boundary_handle)
    require(
        boundary is not None
        and boundary.dxftype() == "LWPOLYLINE"
        and boundary.closed
        and not boundary.has_arc
        and boundary in d.modelspace(),
        "需要已核实的直线闭合轻量多段线",
    )
    require(tuple(boundary.dxf.extrusion) == (0, 0, 1), "不支持倾斜坐标系")
    site = Polygon(ir.site_boundary)
    require(
        site.is_valid
        and site.area > 0
        and site.equals_exact(
            Polygon([(x * factor, y * factor) for x, y in boundary.get_points("xy")]),
            1e-6,
        ),
        "边界不一致",
    )
    seen = set()
    paths = []
    zones = []
    for e in ir.design_entities:
        require(
            e.stable_id not in seen and e.material_id in ir.materials,
            "实体重复或缺材质",
        )
        seen.add(e.stable_id)
        pts = e.geometry
        if e.type in ("plant", "light"):
            from shapely import Point

            require(len(pts) == 1, "点实体坐标错误")
            shape = Point(pts[0]).buffer(e.radius)
        else:
            shape = Polygon(pts)
        require(
            shape.is_valid and shape.area > 0 and site.buffer(1e-7).covers(shape),
            "几何非法或越界 " + e.stable_id,
        )
        if e.type == "path":
            paths.append(shape)
        if e.type == "zone":
            require(all(a.intersection(shape).area < 1e-6 for a in zones), "分区重叠")
            zones.append(shape)
    if paths:
        from shapely import union_all

        require(union_all(paths).geom_type == "Polygon", "道路不连通")
    return d, site


def preview(d, path):
    from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg

    require(
        not any(
            e.dxftype() in ("IMAGE", "OLE2FRAME", "PDFUNDERLAY")
            for e in d.entitydb.values()
        ),
        "含外部图像或嵌入对象，略过自动预览",
    )
    backend = svg.SVGBackend()
    Frontend(RenderContext(d), backend).draw_layout(d.modelspace())
    write(path, backend.get_string(layout.Page(420, 297)))
