from shapely import get_parts
from shapely.geometry import Polygon, box

from .data import Model, Rect


class Item(Model):
    room: str
    kind: str
    bounds: Rect
    height: int


class Interior(Model):
    items: list[Item]
    issues: list[str]


def strips(p, extra=()):
    xs = sorted(
        {a for a, b in p.exterior.coords}
        | {a for h in p.interiors for a, b in h.coords}
        | set(extra)
    )
    for a, c in zip(xs, xs[1:]):
        for part in get_parts(p.intersection(box(a, 0, c, p.bounds[3]))):
            if part.area:
                yield part.bounds


def base(b):
    parts = []
    for f in b.floors:
        z = f.elevation

        def add(kind, mat, x, y, low, X, Y, h):
            if X > x and Y > y and h > low:
                parts.append([f.id, kind, mat, x, y, z + low, X, Y, z + h])

        slab = box(0, 0, *f.size)
        for r in f.holes:
            slab = slab.difference(box(*r))
        for x, y, X, Y in strips(slab):
            add("slab", "floor", x, y, -150, X, Y, 0)
        for i, w in enumerate(f.walls):
            p = Polygon(w)
            for region, h in (
                [(p, f.height - 150)]
                if not f.rear
                else [
                    (p.intersection(box(0, 0, f.size[0], f.rear)), f.height - 150),
                    (p.intersection(box(0, f.rear, *f.size)), 1800),
                ]
            ):
                for poly in get_parts(region):
                    if poly.area:
                        for x, y, X, Y in strips(poly):
                            add(f"wall{i}", "wall", x, y, 0, X, Y, h)
        for i, (kind, x, y, X, Y) in enumerate(f.openings):
            if kind == "gate":
                continue
            win = kind == "window"
            low, h = (700, 2500) if win else (0, 2300)
            add("sill", "wall", x, y, 0, X, Y, low)
            add("header", "wall", x, y, h, X, Y, f.height - 150)
            vertical = X - x < Y - y
            length = max(X - x, Y - y)

            def panel(mat, a, c, L, H, t):
                if vertical:
                    add(
                        f"{kind}{i}",
                        mat,
                        (X + x) / 2 - t,
                        y + a,
                        L,
                        (X + x) / 2 + t,
                        y + c,
                        H,
                    )
                else:
                    add(
                        f"{kind}{i}",
                        mat,
                        x + a,
                        (Y + y) / 2 - t,
                        L,
                        x + c,
                        (Y + y) / 2 + t,
                        H,
                    )

            panel("glass" if win else "accent", 45, length - 45, low + 45, h - 45, 15)
            for a in [0, length - 45]:
                panel("trim", a, a + 45, low, h, 40)
            for L in [low, h - 45]:
                panel("trim", 45, length - 45, L, L + 45, 40)
            if win:
                panel("trim", length * 0.6, length * 0.6 + 34, low + 45, h - 45, 35)
        for s in b.stairs:
            if s.lower != f.id:
                continue
            x, y = s.start
            a, c = s.runs[:2]
            g, w, r = s.going, s.width, s.rise

            def step(i, x, y, X, Y):
                add("stair", "oak", x, y, i * r - 110, X, Y, i * r)

            # Two flights share the last rise of the first flight with the landing.
            treads = a - 1 if len(s.runs) == 2 else a
            for i in range(treads):
                step(i + 1, x + i * g, y, x + i * g + g, y + w)
            x += treads * g
            step(a, x, y, x + w, y + w + s.extra)
            y += w + s.extra
            for i in range(c - 1):
                step(a + i + 1, x, y + i * g, x + w, y + i * g + g)
            if len(s.runs) == 2:
                continue
            d = s.runs[2]
            y += (c - 1) * g
            step(a + c, x, y, x + w, y + w)
            for i in range(d - 1):
                step(a + c + i + 1, x - i * g - g, y, x - i * g, y + w)
    f = b.floors[-1]
    z = f.elevation + f.height
    add("roof", "wall", 0, 0, -150, *f.size, 0)
    return parts


def facade(b, v):
    parts = []
    for f in b.floors:
        W, D = f.size
        D = f.rear or D
        z = f.elevation
        top = z + f.height
        t = v.depth
        mode = v.mode

        def add(mat, x, y, low, X, Y, h):
            parts.append([f.id, mode, mat, x, y, low, X, Y, h])

        band = 320 if mode == "bands" else 120
        for y, Y in [(-t, 0), (D, D + t)]:
            add("wall" if mode == "bands" else "trim", -t, y, top - band, W + t, Y, top)
        for x, X in [(-t, 0), (W, W + t)]:
            add("trim", x, 0, top - band, X, D, top)
        for kind, x, y, X, Y in f.openings:
            if kind == "window" and y == 0:
                add("trim", x - 75, -t * 0.52, z + 2500, X + 75, 0, z + 2570)
                add("accent", x, -90, z + 520, X, 0, z + 700)
                if mode == "bands":
                    add("accent", x, -60, z + 2570, X, 0, top - band)
        if mode == "fins":
            for i in range(7):
                x = W - 105 - i * 90
                if not any(o.y == 0 and o.x < x + 48 and o.X > x for o in f.openings):
                    add("accent", x, -t, z, x + 48, 0, top - band)
            for i in range(9):
                add("accent", W, 360 + i * 175, z, W + t, 420 + i * 175, top - band)
        for o in f.openings:
            if o.kind == "door" and not o.y:
                add("accent", o.x - 270, -t * 1.6, z + 2460, o.X + 270, 0, z + 2580)
                if mode == "portal":
                    for a in (o.x - 220, o.X + 40):
                        add("trim", a, -t, z, a + 180, 0, top - band)
                if mode == "fins":
                    add("accent", o.x - 260, -110, z, o.x, 0, z + 2460)
        if mode == "portal" and z:
            windows = sorted((o for o in f.openings if o.y == 0), key=lambda o: o.x)
            if len(windows) >= 2:
                a, c = windows[0].X, windows[1].x
                add("accent", a, -60, z, c, 0, top - band)
                for x in range(a + 50, c - 40, 135):
                    add("oak", x, -120, z, x + 36, -60, top - band)
                for x in (a, c - 145):
                    add("wall", x, -max(t, 150), z, x + 145, -120, top - band)
    return parts


def furnish(b, layout):
    parts = []
    items = []
    issues = []
    rooms = {r.id for f in b.floors for r in f.spaces}
    if set(layout) - rooms:
        raise ValueError("unknown room")
    for f in b.floors:
        for room, low, u, r, d in f.spaces:
            z = f.elevation
            occupied = []

            def add(mat, x, y, h, X, Y, H):
                parts.append([f.id, room, mat, x, y, z + h, X, Y, z + H])

            if room.startswith("bath") or room in ("garage", "garden", "kitchen"):
                add("stone", low, u, 0, r, d, 8)
            if room not in layout:
                issues.append(room + ": 保留通行或空置")
            for kind, x, y, X, Y, h in layout.get(room, []):
                p = box(x, y, X, Y)
                if (
                    x >= X
                    or y >= Y
                    or h <= 0
                    or h > f.height - 150
                    or not box(low, u, r, d).covers(p)
                    or any(p.intersection(q).area for q in occupied)
                ):
                    raise ValueError(f"家具碰撞/越界 {room} {kind}")
                for o in f.openings:
                    if o.kind == "door" and p.intersects(
                        box(*o[1:]).buffer(max(o.X - o.x, o.Y - o.y))
                    ):
                        issues.append(f"{room} {kind} 门扇邻域待审")
                occupied.append(p)
                items.append(Item(room=room, kind=kind, bounds=(x, y, X, Y), height=h))
                a, c = X - x, Y - y
                if kind == "table" and h < 600:
                    add(
                        "sofa",
                        max(low, x - 450),
                        max(u, y - 450),
                        1,
                        min(r, X + 450),
                        min(d, Y + 450),
                        14,
                    )
                    add(
                        "trim",
                        x + a * 0.2,
                        y + c * 0.3,
                        h,
                        x + a * 0.56,
                        y + c * 0.6,
                        h + 30,
                    )
                    add(
                        "linen",
                        x + a * 0.22,
                        y + c * 0.32,
                        h + 30,
                        x + a * 0.53,
                        y + c * 0.58,
                        h + 52,
                    )
                if kind == "bed":
                    add("oak", x, y, 10, X, Y, 300)
                    add("linen", x, y, 300, X, Y, 550)
                    if a > c:
                        right = x - low > r - X
                        e = X - 90 if right else x
                        add("sofa", e, y, 550, e + 90, Y, h)
                        e = X - 540 if right else x + 100
                        for q in [y + 60, y + c / 2 + 20]:
                            add("linen", e, q, 550, e + 430, q + c / 2 - 80, 705)
                        e = x + 50 if right else X - 760
                        add("sofa", e, y, 550, e + 710, Y, 615)
                    else:
                        add("sofa", x, y, 550, X, y + 90, h)
                        for q in [x + 60, x + a / 2 + 20]:
                            add("linen", q, y + 100, 550, q + a / 2 - 80, y + 530, 705)
                        add("sofa", x, Y - 750, 550, X, Y, 615)
                elif kind in ("table", "chair"):
                    top = 440 if kind == "chair" else h
                    add("oak", x, y, top - 60, X, Y, top)
                    for i in (x + 40, X - 100):
                        for j in (y + 40, Y - 100):
                            add("trim", i, j, 10, i + 60, j + 60, top - 60)
                    if kind == "chair":
                        add("sofa", x, Y - 55, top, X, Y, h)
                elif kind == "sofa":
                    add("sofa", x, y, 65, x + 210, Y, h)
                    for i in range(3):
                        add(
                            "sofa",
                            x + 210,
                            y + i * c / 3 + 20,
                            470,
                            x + 360,
                            y + (i + 1) * c / 3 - 20,
                            820,
                        )
                        if i != 1:
                            add(
                                "accent",
                                x + 360,
                                y + i * c / 3 + 120,
                                470,
                                x + 535,
                                y + i * c / 3 + 515,
                                795,
                            )
                        add(
                            "linen",
                            x + 210,
                            y + i * c / 3,
                            140,
                            X,
                            y + (i + 1) * c / 3,
                            470,
                        )
                    for j in [y, Y - 160]:
                        add("sofa", x + 210, j, 470, X, j + 160, 690)
                elif kind == "planter":
                    add("stone", x, y, 10, X, Y, h)
                    for i in range(5):
                        q = x + (i + 0.5) * a / 5 if a > c else x + a / 2
                        s = y + (i + 0.5) * c / 5 if c > a else y + c / 2
                        add(
                            "green",
                            q - 290,
                            s - 290,
                            h,
                            q + 290,
                            s + 290,
                            h + 480 + 190 * (i % 3),
                        )
                elif kind == "media":
                    add("oak", x, y, 50, X, Y, 450)
                    add("trim", X - 110, y + 140, 670, X, Y - 140, h)
                elif kind == "cabinet":
                    n = max(1, round(max(a, c) / 500))
                    for i in range(n):
                        if a > c:
                            add(
                                "oak",
                                x + a * i / n + 4,
                                y,
                                10,
                                x + a * (i + 1) / n - 4,
                                Y,
                                h,
                            )
                        else:
                            add(
                                "oak",
                                x,
                                y + c * i / n + 4,
                                10,
                                X,
                                y + c * (i + 1) / n - 4,
                                h,
                            )
                elif kind in ("counter", "sink"):
                    add("oak", x, y, 10, X, Y, h - 55)
                    add("ceramic", x, y, h - 55, X, Y, h)
                    if kind == "counter" and max(a, c) > 1700:
                        if a > c:
                            add(
                                "trim",
                                x + a * 0.28,
                                y + 65,
                                h,
                                x + a * 0.62,
                                Y - 65,
                                h + 22,
                            )
                            for t in (0.36, 0.54):
                                add(
                                    "stone",
                                    x + a * t - 95,
                                    y + c / 2 - 95,
                                    h + 22,
                                    x + a * t + 95,
                                    y + c / 2 + 95,
                                    h + 36,
                                )
                        else:
                            add(
                                "stone",
                                x + 70,
                                y + c * 0.5,
                                h,
                                X - 70,
                                y + c * 0.72,
                                h + 15,
                            )
                            add(
                                "trim",
                                x + 35,
                                y + c * 0.61,
                                h,
                                x + 70,
                                y + c * 0.61 + 35,
                                h + 320,
                            )
                            add(
                                "trim",
                                x + 70,
                                y + c * 0.61,
                                h + 290,
                                x + 245,
                                y + c * 0.61 + 35,
                                h + 320,
                            )
                    if kind == "sink":
                        add("stone", x + 90, y + 95, h, X - 90, Y - 95, h + 12)
                elif kind == "wc":
                    add("ceramic", x, y, 10, X, Y, 410)
                    add("ceramic", x, Y - 165, 410, X, Y, h)
                elif kind == "shower":
                    add("ceramic", x, y, 10, X, Y, h)
                    add("glass", x, y, h, x + 20, Y, 1940)
                else:
                    raise ValueError(kind)
    return parts, Interior(items=items, issues=issues)


def layout_rooms(b, fixed):
    """Try wall-adjacent placements in mm, reserving doors and circulation."""
    catalog = {
        "bed": [("bed", 2100, 1500, 950), ("cabinet", 1800, 600, 2250)],
        "living": [("sofa", 950, 2400, 850), ("table", 900, 1250, 440)],
        "kitchen": [("counter", 2400, 600, 900)],
        "bath": [
            ("sink", 800, 500, 850),
            ("wc", 440, 700, 710),
            ("shower", 900, 900, 70),
        ],
    }
    issues = []
    result = dict(fixed)
    for f in b.floors:
        for room, x, y, X, Y in f.spaces:
            if room in fixed:
                continue
            usage = "bed" if room.startswith("master") else room.rstrip("0123456789")
            if usage not in catalog:
                continue
            result[room] = []
            reserved = [
                box(*o[1:]).buffer(max(o.X - o.x, o.Y - o.y))
                for o in f.openings
                if o.kind == "door"
            ]
            for kind, a, c, h in catalog[usage]:
                for u, v in [
                    (x + 60, y + 60),
                    (X - a - 60, y + 60),
                    (x + 60, Y - c - 60),
                    (X - a - 60, Y - c - 60),
                ]:
                    p = box(u, v, u + a, v + c)
                    if not box(x, y, X, Y).covers(p) or any(
                        p.intersects(q) for q in reserved
                    ):
                        continue
                    if h > 700 and any(
                        o.kind == "window" and p.distance(box(*o[1:])) < 100
                        for o in f.openings
                    ):
                        continue
                    reserved.append(p.buffer(600))
                    result[room].append([kind, u, v, u + a, v + c, h])
                    break
                else:
                    issues.append(f"{room} 无合适位置 {kind}")
    return result, issues
