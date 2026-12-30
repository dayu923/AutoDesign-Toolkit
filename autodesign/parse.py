import pymupdf
from PIL import Image, ImageDraw
from shapely.geometry import Polygon

from .data import Building, digest, read, save


def inspect(path, out):
    meta = dict(source_path=path.name, sha256=digest(path), status="NEEDS_REVIEW")
    ext = path.suffix.lower()
    if ext == ".pdf":
        pages = []
        with pymupdf.open(path) as doc:
            for i, page in enumerate(doc, 1):
                drawings = page.get_drawings()
                candidates = []
                for d in drawings:
                    items = d["items"]
                    if not d["fill"] or max(d["fill"]) > 0.25 or len(items) > 256:
                        continue
                    if items[0][0] == "re" and len(items) == 1:
                        r = items[0][1]
                        pts = [r.tl, r.tr, r.br, r.bl]
                    elif all(
                        k[0] == "l"
                        and (abs(k[1].x - k[2].x) < 0.01 or abs(k[1].y - k[2].y) < 0.01)
                        for k in items
                    ):
                        pts = [k[1] for k in items]
                        if items[-1][2] != pts[0]:
                            pts.append(items[-1][2])
                    else:
                        continue
                    coords = [tuple(p * page.rotation_matrix) for p in pts]
                    if (
                        len(coords) >= 4
                        and Polygon(coords).is_valid
                        and Polygon(coords).area > 30
                    ):
                        candidates.append(coords)
                pages.append(
                    dict(
                        page=i,
                        paths=len(drawings),
                        text=page.get_text(),
                        candidates=candidates,
                    )
                )
                page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).save(out / f"page{i}.png")
        meta["pages"] = pages
    elif ext == ".dxf":
        import ezdxf
        from ezdxf.disassemble import recursive_decompose

        doc = ezdxf.readfile(path)
        meta.update(
            units=doc.units,
            lines=[
                (e.dxf.layer, tuple(e.dxf.start), tuple(e.dxf.end))
                for e in recursive_decompose(doc.modelspace())
                if e.dxftype() == "LINE"
            ],
        )
    elif ext == ".json":
        meta["data"] = read(path)
    else:
        with Image.open(path) as im:
            meta["size"] = im.size
            im.verify()
    save(out / "raw.json", meta)
    return meta


def parse(root, out):
    src = root / "input"
    if (src / "building.json").exists():
        b = Building.model_validate_json((src / "building.json").read_text())
    else:
        (pdf,) = src.glob("*.pdf")
        raw = inspect(pdf, out)
        obj = read(src / "review.json")
        obj["evidence"] = []
        z = 0
        for floor, page in zip(obj["floors"], raw["pages"], strict=True):
            walls = page["candidates"]
            xs, ys = zip(*(p for wall in walls for p in wall))
            x, y = min(xs), min(ys)
            scale = floor["size"][0] / (max(xs) - x)
            if abs((max(ys) - y) * scale - floor["size"][1]) > 5:
                raise ValueError("尺寸矛盾")
            floor.update(
                elevation=z,
                walls=[
                    [
                        [round((u - x) * scale, -1), round((v - y) * scale, -1)]
                        for u, v in wall
                    ]
                    for wall in walls
                ],
            )
            z += floor["height"]
            i = page["page"]
            obj["evidence"].append(
                dict(
                    page=i,
                    source=pdf.name,
                    sha256=raw["sha256"],
                    origin_pt=[x, y],
                    mm_per_pt=scale,
                    status="NEEDS_REVIEW",
                    observed_depth=(max(ys) - y) * scale,
                )
            )
            im = Image.open(out / f"page{i}.png").convert("RGB")
            draw = ImageDraw.Draw(im, "RGBA")
            for w in floor["walls"]:
                draw.polygon(
                    [(2 * (x + u / scale), 2 * (y + v / scale)) for u, v in w],
                    fill=(0, 210, 190, 190),
                )
            for _, a, c, d, e in floor["openings"]:
                draw.rectangle(
                    (
                        2 * (x + a / scale),
                        2 * (y + c / scale),
                        2 * (x + d / scale),
                        2 * (y + e / scale),
                    ),
                    fill=(255, 100, 20, 140),
                )
            im.save(out / f"overlay{i}.png")
        save(out / "normalized.json", obj)
        b = Building.model_validate(obj)
    save(out / "building.json", b.model_dump())
    return b
