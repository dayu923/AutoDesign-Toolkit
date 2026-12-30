from typing import Literal
from pathlib import Path
import math
from shapely.geometry import MultiPoint
from pydantic import Field
from .data import Model


class Brief(Model):
    domain: Literal["architecture", "interior", "facade"] = "architecture"
    floors: list[str] | None = None
    rooms: list[str] | None = None
    views: list[str] | None = None
    limit: int | None = Field(default=None, gt=0)


def choose(b, views, brief):
    floors = [f for f in b.floors if brief.floors is None or f.id in brief.floors]
    if not floors or set(brief.floors or []) - {f.id for f in floors}:
        raise ValueError("楼层范围无效")
    rooms = [s.id for f in floors for s in f.spaces]
    if set(brief.rooms or []) - set(rooms):
        raise ValueError("房间不在设计范围内")
    selected = brief.views
    if selected:
        for key in selected:
            kind, _, name = key.partition("_")
            if kind in ("plan", "axon") and name not in {f.id for f in floors}:
                raise ValueError("视图楼层超出范围")
            if kind in ("room", "detail") and name not in (
                rooms if brief.rooms is None else brief.rooms
            ):
                raise ValueError("视图房间超出范围")
            if brief.domain == "facade" and kind in ("room", "detail", "plan", "axon"):
                raise ValueError("立面任务不包含室内视图")
    if selected is None:
        if brief.domain == "facade":
            selected = ["approach", "rear"]
        elif brief.domain == "interior" or brief.rooms is not None:
            selected = [
                "room_" + r for r in (rooms if brief.rooms is None else brief.rooms)
            ]
        else:
            selected = [kind + f.id for f in floors for kind in ("plan_", "axon_")]
            selected += ["approach"]
            if any(r.startswith(("garden", "garage")) for r in rooms):
                selected += ["rear"]
            for family in ("living", "master"):
                main = next((r for r in rooms if r.startswith(family)), None)
                if main:
                    selected.append("room_" + main)
    selected = list(dict.fromkeys(selected))
    if not selected or set(selected) - views.keys():
        raise ValueError(f"无可用视图或不支持 {set(selected) - views.keys()}")
    if brief.limit and len(selected) > brief.limit:
        raise ValueError(
            f"清单需 {len(selected)} 张，超过上限 {brief.limit}，请调整范围"
        )
    return {k: views[k] for k in selected}


ROOMS = {
    "living": "客餐厅",
    "bed": "卧室",
    "master": "主卧",
    "kitchen": "厨房",
    "bath": "卫生间",
    "garage": "车库",
    "hall": "走廊",
    "garden": "露天小院",
}
TITLES = {
    "plan": "尺寸户型",
    "axon": "空间轴测",
    "approach": "入口外观",
    "rear": "后院外观",
    "front": "正面外观",
    "left": "左侧外观",
    "right": "右侧外观",
    "aerial": "鸟瞰",
    "night": "夜景",
    "elevation": "正投影",
}


def room_name(name):
    family = name.rstrip("0123456789")
    if family not in ROOMS:
        return name
    return ROOMS.get(family, family) + (
        name[len(family) :] if family in ("bed", "bath") else ""
    )


def title(key):
    kind, _, name = key.partition("_")
    if kind in ("room", "detail"):
        return room_name(name) + ("细节" if kind == "detail" else "")
    return TITLES.get(kind, kind) + (" " + name if name else "")


def sheet(w, file, v, building):
    import os
    from PIL import Image, ImageDraw, ImageFont, ImageFilter

    im = Image.open(w / file).convert("RGBA")
    width, height = im.size
    unit = max(im.size) / 2560
    flat = v.get("mode") == "plan"
    dark = v.get("mode") == "axon" or (v.get("night") and "caption" in v)
    paper = "#f8f5ed" if not dark else "#414448"
    base = Image.new("RGB", im.size, paper)
    if "cut" in v:
        f = next(f for f in building["floors"] if f["id"] == v["cut"])
        W, D = f["size"]
        scale = max(im.size) / v["ortho"] / 1000
        a, b, c = [p - t for p, t in zip(v["pos"], v["target"])]
        sign = -1 if v.get("paper_y_down") else 1
        b *= sign
        horizontal = math.hypot(a, b)
        length = math.hypot(a, b, c)

        def xy(x, y, z=0):
            x -= v["target"][0] * 1000
            y = sign * (y - v["target"][1] * 1000)
            z += (v["level"] - v["target"][2]) * 1000
            return (
                width / 2 + scale * (x * (-b) + y * a) / horizontal,
                height / 2
                - scale * ((-a * x - b * y) * c / horizontal + z * horizontal) / length,
            )

        if v.get("lower"):
            # Confine the lower stair to the projected storey envelope.
            hull = MultiPoint(
                [
                    xy(x, y, z)
                    for x in (0, W)
                    for y in (0, D)
                    for z in (-150, f["height"])
                ]
            ).convex_hull
            channel = im.getchannel("A")
            mask = Image.new("L", im.size)
            ImageDraw.Draw(mask).polygon(list(hull.exterior.coords), fill=255)
            channel.paste(0, mask=mask.point(lambda x: 255 - x))
            im.putalpha(channel)
        shadow = (
            im.getchannel("A")
            .filter(ImageFilter.GaussianBlur(24 * unit))
            .point(lambda x: x * 0.33)
        )
        base.paste(
            "#151717", (0, int(22 * unit), width, height + int(22 * unit)), shadow
        )
    base.paste(im, mask=im.getchannel("A"))
    draw = ImageDraw.Draw(base, "RGBA")
    ink = "#303833" if not dark else "#f6f2e8"
    fontfile = os.getenv("AUTODESIGN_FONT", "/System/Library/Fonts/STHeiti Medium.ttc")

    def label(x, y, text, size, fill=ink, bg=None, align="mm"):
        font = ImageFont.truetype(fontfile, round(size * unit))
        if bg:
            left_px, t, r, b = draw.textbbox((x, y), text, font=font, anchor=align)
            draw.rounded_rectangle(
                (left_px - unit * 14, t - unit * 10, r + unit * 14, b + unit * 10),
                radius=unit * 8,
                fill=bg,
            )
        draw.text((x, y), text, font=font, fill=fill, anchor=align)

    if "caption" in v and not flat:
        label(width / 2, height - 54 * unit, f"{W} × {D} × {f['height']} mm", 33)
    if flat:
        left, bottom = xy(0, 0)
        right, top = xy(W, D)
        top, bottom = sorted((top, bottom))
        stroke = max(1, round(unit * 2))

        def line(*coords):
            draw.line(coords, fill="#65675e", width=stroke)

        yy = top - 100 * unit
        xx = right + 83 * unit
        line(left, yy, right, yy)
        line(xx, top, xx, bottom)
        for x in (left, right):
            line(x, yy - 20 * unit, x, top - 30 * unit)
            line(x - 12 * unit, yy + 12 * unit, x + 12 * unit, yy - 12 * unit)
        for y in (top, bottom):
            line(right + 12 * unit, y, xx + 25 * unit, y)
            line(xx - 12 * unit, y + 12 * unit, xx + 12 * unit, y - 12 * unit)
        label(width / 2, yy, str(W), 43, bg=paper)
        label(xx, (top + bottom) / 2, str(D), 39, bg=paper)
        for name, x, y, X, Y in f["spaces"]:
            label(
                *xy((x + X) / 2, (y + Y) / 2),
                room_name(name),
                34,
                bg=(255, 253, 245, 206),
            )
        label(
            width / 2,
            bottom + 50 * unit,
            "后侧   /   mm" if sign < 0 else "前侧   /   mm",
            32,
        )
        if f.get("rear") and len(building["floors"]) > 1:
            depth = building["floors"][1]["size"][1]
            if depth < D - 1000:
                split = xy(0, depth)[1]
                side = left - 100 * unit
                line(side, top, side, bottom)
                for y in (top, split, bottom):
                    line(side - 14 * unit, y, left - 8 * unit, y)
                    line(side - 9 * unit, y + 9 * unit, side + 9 * unit, y - 9 * unit)
                label(
                    side,
                    (split + top) / 2,
                    str(depth if sign < 0 else D - depth),
                    34,
                    bg=paper,
                )
                label(
                    side,
                    (split + bottom) / 2,
                    str(D - depth if sign < 0 else depth),
                    34,
                    bg=paper,
                )
    if "cut" in v:
        label(
            48 * unit,
            48 * unit,
            "AUTO DESIGN    /    " + v.get("caption", title(Path(file).stem)),
            35,
            align="lm",
        )
    label(
        width - 52 * unit,
        height - 49 * unit,
        "概念稿  ·  待复核",
        26,
        fill="white",
        bg=(24, 32, 34, 184),
        align="rm",
    )
    return base
