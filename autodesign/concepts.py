"""Parametric studies. All input and part bounds are in millimetres."""

from math import ceil, sqrt
from typing import Literal

from pydantic import Field, PositiveInt, model_validator

from .data import Model

DOMAINS = {
    "office": ("办公空间", "工位布置", "工位"),
    "retail": ("商铺", "陈列布局", "展架"),
    "restaurant": ("餐饮空间", "餐位布置", "餐桌"),
    "landscape": ("庭院景观", "景观总平面", "树池"),
    "exhibition": ("展厅展台", "展位布局", "展品台"),
    "product": ("产品", "顶部尺寸", "产品"),
    "furniture": ("家具", "顶部尺寸", "家具"),
}
OBJECTS = {
    "product": ("lamp", "speaker", "bottle"),
    "furniture": ("table", "chair", "cabinet"),
}
THEMES = {
    "natural": ("EEE9DF", "BF8855", "386455", "343D38", "D5C6AC"),
    "industrial": ("B5B8B8", "93603C", "C96334", "262F37", "60707A"),
    "gallery": ("FBF9F6", "D5AD82", "3153A2", "222737", "DDDEE4"),
    "warm": ("F3DCC4", "A2603B", "923D32", "4C2E22", "DEA270"),
}


class Component(Model):
    name: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9]{0,19}$")
    shape: Literal["box", "cylinder", "sphere"] = "box"
    material: Literal[
        "oak",
        "trim",
        "accent",
        "ceramic",
        "glass",
        "linen",
        "stone",
        "green",
        "wall",
        "metal",
        "water",
    ]
    bounds: tuple[float, float, float, float, float, float]


UNITS = {
    "desk": (1400, 1350, "工位"),
    "dining": (1850, 1200, "餐桌"),
    "shelf": (1300, 650, "展架"),
    "plinth": (850, 850, "展品台"),
    "tree": (1200, 1200, "树池"),
    "pond": (2200, 1500, "水景"),
    "bench": (1800, 650, "长凳"),
    "counter": (1800, 800, "接待台"),
    "pergola": (2400, 2000, "廊架"),
}
DEFAULTS = {
    "office": ("desk", 6),
    "restaurant": ("dining", 4),
    "retail": ("shelf", 4),
    "landscape": ("tree", 4),
    "exhibition": ("plinth", 3),
}


class Module(Model):
    kind: Literal[
        "desk",
        "dining",
        "shelf",
        "plinth",
        "tree",
        "pond",
        "bench",
        "counter",
        "pergola",
    ]
    center: tuple[int, int]


class Concept(Model):
    domain: Literal[
        "office",
        "retail",
        "restaurant",
        "landscape",
        "exhibition",
        "product",
        "furniture",
    ]
    project_id: str = Field(min_length=1, max_length=64)
    size: tuple[PositiveInt, PositiveInt, PositiveInt]
    kind: str | None = None
    style: Literal["natural", "industrial", "gallery", "warm"] = "natural"
    accent: str | None = Field(default=None, pattern="^[0-9a-fA-F]{6}$")
    count: int | None = Field(default=None, ge=1, le=60)
    columns: PositiveInt | None = None
    aisle: int = Field(default=800, ge=0, le=5000)
    positions: list[tuple[int, int]] | None = Field(
        default=None, min_length=1, max_length=60
    )
    modules: list[Module] | None = Field(default=None, min_length=1, max_length=60)
    components: list[Component] = Field(default_factory=list, max_length=300)
    views: (
        list[Literal["layout", "axon", "hero", "front", "side", "detail", "night"]]
        | None
    ) = Field(default=None, min_length=1)
    limit: PositiveInt | None = None
    focus: tuple[int, int, int, PositiveInt] | None = None
    assumptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def dimensions(self):
        W, D, H = self.size
        if self.domain in OBJECTS:
            if (
                any(
                    v is not None
                    for v in (self.positions, self.count, self.columns, self.modules)
                )
                or "aisle" in self.model_fields_set
                and self.aisle != 800
            ):
                raise ValueError("单体设计不使用空间排布参数")
            if self.kind is None:
                self.kind = OBJECTS[self.domain][0]
            if self.kind not in OBJECTS[self.domain] and not (
                self.kind == "custom" and self.components
            ):
                raise ValueError("不支持的单体类型，可用 custom 配合 components")
            if min(self.size) < 30 or max(self.size) > 10000:
                raise ValueError("单体尺寸范围 30 至 10000 mm")
        elif (
            self.kind or min(W, D) < 2000 or not 2200 <= H <= 12000 or max(W, D) > 60000
        ):
            raise ValueError(
                "空间需提供 2 至 60 m 的宽深、2.2 至 12 m 的高度，不使用 kind"
            )
        if self.modules and (self.positions or self.count or self.columns):
            raise ValueError("混合布置 modules 不能同时指定自动排布参数")
        if self.positions and (
            self.columns or self.count not in (None, len(self.positions))
        ):
            raise ValueError("自定位置时不能指定列数，数量需一致")
        if self.focus and not all(0 <= v <= d for v, d in zip(self.focus, self.size)):
            raise ValueError("局部镜头中心越界")
        return self


def palette(c):
    wall, oak, accent, trim, linen = THEMES[c.style]
    return dict(
        wall=wall,
        oak=oak,
        accent=c.accent or accent,
        trim=trim,
        linen=linen,
        white="F4F3EF",
        ceramic="F6F3EB",
        glass="95BCCA",
        green="4D7751",
        leaf="83A35C",
        stone="ACA598",
        floor="DBD2C1",
        metal="5F6970",
        water="488E99",
    )


def sites(c):
    """Fit units into the usable rectangle, reserving front circulation and rear service."""
    W, D, _ = c.size
    kind, n = DEFAULTS[c.domain]
    u, v, _ = UNITS[kind]
    rear = {
        "office": 1000,
        "restaurant": 1500,
        "retail": 1100,
        "exhibition": 600,
        "landscape": 500,
    }[c.domain]
    a = c.aisle
    left, right = 250 + u / 2, W - 250 - u / 2
    front, back = a + v / 2, D - rear - a - v / 2
    maxcols = int((right - left) // (u + a)) + 1
    maxrows = int((back - front) // (v + a)) + 1
    if not c.modules and min(maxcols, maxrows) < 1:
        raise ValueError("空间不足，请扩大尺寸或复核通道与服务区")
    if c.modules:
        points = [m.center for m in c.modules]
    elif c.positions:
        points = c.positions
    else:
        count = c.count or min(n, maxcols * maxrows)
        cols = c.columns or min(
            maxcols, count, max(ceil(count / maxrows), round(sqrt(count * W / D)))
        )
        rows = ceil(count / cols)
        if cols > min(count, maxcols) or rows > maxrows:
            raise ValueError(f"排布放不下，当前通道下最多 {maxcols} 列 × {maxrows} 行")
        points = []
        for i in range(count):
            row, col = divmod(i, cols)
            width = min(cols, count - row * cols)
            x = W / 2 + (col - (width - 1) / 2) * (right - left + u + a) / max(width, 1)
            y = (front + back) / 2 + (row - (rows - 1) / 2) * (
                back - front + v + a
            ) / rows
            points.append((x, y))
    layout = []
    for i, (x, y) in enumerate(points):
        key = c.modules[i].kind if c.modules else kind
        u, v, _ = UNITS[key]
        if not (
            250 + u / 2 <= x <= W - 250 - u / 2
            and a + v / 2 <= y <= D - rear - a - v / 2
        ):
            raise ValueError(f"单元 {i + 1} 侵入边界或预留通道")
        for j, (_, X, Y, U, V) in enumerate(layout):
            if (
                abs(x - X) < (u + U) / 2 + a - 1e-6
                and abs(y - Y) < (v + V) / 2 + a - 1e-6
            ):
                raise ValueError(f"单元 {i + 1} 与单元 {j + 1} 冲突或间距不足")
        layout.append((key, x, y, u, v))
    return layout


def geometry(c):
    W, D, H = c.size
    domain = c.domain
    parts = []
    zones = []

    def part(name, mat, x, y, z, X, Y, Z, shape="box"):
        if not (
            0 <= x < X <= W
            and 0 <= y < Y <= D
            and (-150 if name == "slab" and not parts and domain not in OBJECTS else 0)
            <= z
            < Z
            <= H
        ):
            raise ValueError(f"{name} 超出给定尺寸或构件尺寸无效")
        parts.append(["S", shape + "_" + name, mat, x, y, z, X, Y, Z])

    def roundpart(name, mat, x, y, z, r, h, shape="cylinder"):
        part(name, mat, x - r, y - r, z, x + r, y + r, z + h, shape)

    def unit(name, mat, x, y, z, X, Y, Z, shape="box"):
        part(name, mat, x * W, y * D, z * H, X * W, Y * D, Z * H, shape)

    if domain in OBJECTS:
        k = c.kind
        if k == "lamp":
            unit("foot", "trim", 0.17, 0.17, 0, 0.83, 0.83, 0.075, "cylinder")
            unit("inlay", "oak", 0.21, 0.21, 0.075, 0.79, 0.79, 0.09, "cylinder")
            unit("stem", "metal", 0.46, 0.46, 0.09, 0.54, 0.54, 0.70, "cylinder")
            unit("shade", "accent", 0, 0, 0.63, 1, 1, 1, "sphere")
            unit("diffuser", "ceramic", 0.05, 0.05, 0.655, 0.95, 0.95, 0.74, "cylinder")
        elif k == "speaker":
            unit("case", "oak", 0, 0.08, 0, 1, 1, 1)
            unit("baffle", "trim", 0.035, 0.05, 0.02, 0.965, 0.08, 0.98)
            for z, h in [(0.33, 0.49), (0.77, 0.23)]:
                for r, t, m in [
                    (1, 0.025, "metal"),
                    (0.9, 0.012, "trim"),
                    (0.36, 0, "accent"),
                ]:
                    unit(
                        "driver",
                        m,
                        0.5 - h * r * 0.81,
                        t,
                        z - h * r / 2,
                        0.5 + h * r * 0.81,
                        0.055,
                        z + h * r / 2,
                        "sphere",
                    )
        elif k == "bottle":
            for name, m, r, z, Z in [
                ("bottom", "accent", 0.5, 0, 0.28),
                ("body", "accent", 0.5, 0.47, 0.72),
                ("collar", "metal", 0.24, 0.79, 0.85),
                ("lid", "oak", 0.27, 0.85, 1),
                ("band", "ceramic", 0.5, 0.28, 0.47),
            ]:
                unit(name, m, 0.5 - r, 0.5 - r, z, 0.5 + r, 0.5 + r, Z, "cylinder")
            unit("shoulder", "accent", 0, 0, 0.60, 1, 1, 0.82, "sphere")
        elif k in ("table", "chair"):
            s = 0.90 if k == "table" else 0.46
            for x in (0.05, 0.86):
                for y in (0.05, 0.86):
                    unit("leg", "oak", x, y, 0, x + 0.09, y + 0.09, s)
            unit(
                "seat" if k == "chair" else "top",
                "linen" if k == "chair" else "oak",
                0,
                0,
                s,
                1,
                1,
                s + 0.10,
            )
            if k == "chair":
                for x in (0.05, 0.86):
                    unit("backpost", "oak", x, 0.86, s + 0.10, x + 0.09, 0.95, 0.93)
                unit("back", "accent", 0, 0.78, 0.70, 1, 0.86, 1)
            else:
                unit("rail", "trim", 0.14, 0.06, 0.77, 0.86, 0.12, s)
                unit("rail", "trim", 0.14, 0.88, 0.77, 0.86, 0.94, s)
        elif k == "cabinet":
            unit("plinth", "trim", 0.05, 0.15, 0, 0.95, 0.94, 0.09)
            unit("body", "oak", 0, 0.12, 0.09, 1, 1, 1)
            for x in (0.01, 0.505):
                unit("door", "accent", x, 0.06, 0.1, x + 0.485, 0.12, 0.99)
            for x in (0.45, 0.53):
                unit("handle", "metal", x, 0, 0.45, x + 0.02, 0.06, 0.65)
        focus = [0.5 * W, 0.3 * D, 0.65 * H, max(W, D, H) * 0.85]
    else:
        layout = sites(c)
        part("slab", "green" if domain == "landscape" else "floor", 0, 0, -120, W, D, 0)
        if domain != "landscape":
            part("backdrop", "wall", 0, D - 100, 0, W, D, H)
            if domain != "exhibition":
                part("side", "wall", 0, 0, 0, 100, D - 100, H)
            part(
                "panel",
                "accent",
                0.17 * W,
                D - 170,
                0.17 * H,
                0.83 * W,
                D - 100,
                0.86 * H,
            )
            for i in range(15):
                x = W * (0.20 + 0.042 * i)
                part(
                    "slat",
                    "oak",
                    x,
                    D - 200,
                    0.24 * H,
                    x + W * 0.012,
                    D - 170,
                    0.78 * H,
                )
            if domain == "exhibition":
                part("fascia", "accent", 0, 0, H - 330, W, 200, H)
                for x in (0, W - 130):
                    part("post", "trim", x, 0, 0, x + 130, 130, H - 330)
            else:
                part("service", "oak", 0.17 * W, D - 920, 0, 0.83 * W, D - 210, 880)
                part("surface", "stone", 0.16 * W, D - 940, 880, 0.84 * W, D - 205, 930)
                if domain == "restaurant":
                    for i in range(3):
                        x = W * (0.3 + 0.2 * i)
                        roundpart("cable", "trim", x, D - 570, H * 0.72, 9, H * 0.28)
                        roundpart(
                            "pendant",
                            "accent",
                            x,
                            D - 570,
                            H * 0.72 - 160,
                            145,
                            160,
                            "sphere",
                        )
        else:
            part("path", "stone", 0, 0, 0, W, max(1, c.aisle), 38)
            part("edge", "oak", 0, D - 460, 0, W, D, 360)
            for i in range(5):
                part(
                    "bench",
                    "linen",
                    W * (0.04 + 0.19 * i),
                    D - 438,
                    360,
                    W * (0.2 + 0.19 * i),
                    D - 20,
                    425,
                )
        for i, (module, x, y, u, v) in enumerate(layout, 1):
            zones.append(
                [
                    UNITS[module][2] + str(i),
                    x - u / 2,
                    y - v / 2,
                    x + u / 2,
                    y + v / 2,
                ]
            )
            if module == "desk":
                part("desk", "oak", x - 700, y - 25, 710, x + 700, y + 675, 750)
                for dx in (-640, 600):
                    part("leg", "trim", x + dx, y + 20, 0, x + dx + 40, y + 640, 710)
                part("stand", "metal", x - 35, y + 415, 750, x + 35, y + 475, 915)
                part("display", "trim", x - 285, y + 425, 915, x + 285, y + 460, 1255)
                part("screen", "accent", x - 268, y + 418, 935, x + 268, y + 425, 1238)
                part("keys", "metal", x - 200, y + 70, 750, x + 200, y + 200, 768)
                roundpart("base", "trim", x, y - 355, 0, 225, 35)
                roundpart("post", "metal", x, y - 355, 35, 38, 380)
                part("chair", "linen", x - 250, y - 605, 415, x + 250, y - 95, 500)
                part("back", "accent", x - 245, y - 675, 450, x + 245, y - 605, 935)
            elif module == "dining":
                roundpart("foot", "trim", x, y, 0, 270, 32)
                roundpart("column", "trim", x, y, 32, 65, 678)
                roundpart("dining", "oak", x, y, 710, 470, 48)
                roundpart("vase", "accent", x, y, 758, 56, 165)
                for sign in (-1, 1):
                    X = x + sign * 690
                    roundpart("plate", "ceramic", x + sign * 285, y, 758, 119, 18)
                    roundpart("seat", "linen", X, y, 410, 210, 85)
                    roundpart("post", "trim", X, y, 0, 60, 410)
                    part(
                        "back",
                        "accent",
                        X + sign * 194 - 30,
                        y - 185,
                        445,
                        X + sign * 194 + 30,
                        y + 185,
                        860,
                    )
            elif module == "shelf":
                for dx in (-640, 590):
                    part("rail", "trim", x + dx, y - 305, 0, x + dx + 50, y + 305, 1550)
                for j in range(4):
                    z = 90 + 380 * j
                    part("shelf", "oak", x - 590, y - 310, z, x + 590, y + 310, z + 38)
                    for n in range(5):
                        X = x - 460 + n * 230
                        roundpart(
                            "stock",
                            ("accent", "ceramic", "linen")[(n + j) % 3],
                            X,
                            y,
                            z + 38,
                            78,
                            160 + 40 * (n % 3),
                        )
            elif module == "plinth":
                part("plinth", "ceramic", x - 415, y - 415, 0, x + 415, y + 415, 850)
                part("cap", "trim", x - 425, y - 425, 850, x + 425, y + 425, 890)
                roundpart(
                    "exhibit",
                    "accent",
                    x,
                    y,
                    890,
                    290,
                    590,
                    "sphere" if i % 2 else "cylinder",
                )
            elif module == "pond":
                part("pool", "stone", x - 1100, y - 750, 0, x + 1100, y + 750, 170)
                part("water", "water", x - 1010, y - 660, 170, x + 1010, y + 660, 192)
                for off in (-700, -200, 300, 800):
                    part(
                        "stepping",
                        "ceramic",
                        x + off - 160,
                        y - 240,
                        192,
                        x + off + 160,
                        y + 240,
                        250,
                    )
            elif module == "counter":
                part("reception", "accent", x - 840, y - 340, 0, x + 840, y + 340, 990)
                part("cap", "oak", x - 900, y - 400, 990, x + 900, y + 400, 1040)
            elif module == "bench":
                for off in (-710, 710):
                    part(
                        "support",
                        "trim",
                        x + off - 50,
                        y - 290,
                        0,
                        x + off + 50,
                        y + 290,
                        410,
                    )
                for off in (-260, -130, 0, 130, 260):
                    part(
                        "slat",
                        "oak",
                        x - 900,
                        y + off - 55,
                        410,
                        x + 900,
                        y + off + 55,
                        465,
                    )
            elif module == "pergola":
                for dx in (-1090, 1090):
                    for dy in (-900, 900):
                        part(
                            "upright",
                            "oak",
                            x + dx - 70,
                            y + dy - 70,
                            0,
                            x + dx + 70,
                            y + dy + 70,
                            2180,
                        )
                    part(
                        "beam",
                        "trim",
                        x + dx - 85,
                        y - 1000,
                        2180,
                        x + dx + 85,
                        y + 1000,
                        2320,
                    )
                for off in range(-900, 901, 180):
                    part(
                        "rafter",
                        "oak",
                        x - 1200,
                        y + off - 45,
                        2320,
                        x + 1200,
                        y + off + 45,
                        2440,
                    )
            else:
                roundpart("bed", "stone", x, y, 0, 600, 250)
                roundpart("soil", "oak", x, y, 250, 530, 25)
                roundpart("trunk", "oak", x, y, 275, 80, H * 0.56)
                roundpart(
                    "crown",
                    "leaf" if i % 2 else "green",
                    x,
                    y,
                    H * 0.42,
                    580,
                    H * 0.58,
                    "sphere",
                )
                for dx, dy in ((360, 0), (-300, 150), (0, -330)):
                    roundpart("shrub", "leaf", x + dx, y + dy, 275, 180, 320, "sphere")
        key, x, y, u, v = layout[0]
        focus = [
            x,
            y,
            H * 0.45 if key == "tree" else 760,
            max(2200, u * 1.65, H * 1.1 if key == "tree" else 0),
        ]
    for item in c.components:
        part(item.name, item.material, *item.bounds, item.shape)
    if not parts or any(
        max(p[6 + i] for p in parts) - min(p[3 + i] for p in parts) < 1
        for i in range(3)
    ):
        raise ValueError("无有效模型")
    if domain in OBJECTS and any(
        min(p[3 + i] for p in parts) != 0 or max(p[6 + i] for p in parts) != span
        for i, span in enumerate(c.size)
    ):
        raise ValueError("单体外包尺寸与 size 不一致")
    return parts, zones, c.focus or focus
