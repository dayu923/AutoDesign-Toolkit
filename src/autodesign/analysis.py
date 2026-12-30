import random
from collections import Counter
from math import atan2, cos, dist, sin
from xml.sax.saxutils import escape

from shapely import LineString, Point, Polygon, affinity, union_all

from .io import require, write


def vector(ir, item, path):
    kind = item.subtype
    site = Polygon(ir.site_boundary)
    entities = [
        (
            e,
            Point(e.geometry[0]).buffer(e.radius)
            if len(e.geometry) == 1
            else Polygon(e.geometry),
        )
        for e in ir.design_entities
    ]

    def group(*types):
        return [(e, g) for e, g in entities if e.type in types]

    plants = group("plant")
    trees = [g for e, g in plants if e.height > 2]
    paths = group("path")
    seats = group("seat")
    lights = group("light")
    hard = union_all(
        [
            g
            for e, g in group("path", "paving")
            if e.material_id not in ("grass", "sage")
        ]
    )
    focus = site
    context = kind in ("context0", "context1")
    if kind == "context0":
        focus = site.buffer(25)
    if kind == "detail":
        require(seats, "缺节点")
        focus = seats[-1][1].buffer(4)
    x, y = focus.centroid.coords[0]
    left, b, r, t = focus.bounds
    scale = 700 / max(r - left, t - b)

    def xy(p):
        return (410 + (p[0] - x) * scale, 425 - (p[1] - y) * scale)

    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="860">',
        '<rect width="1200" height="860" fill="#f6f4ed"/>',
    ]

    def text(a, b, s, size=26, color="#25463f"):
        out.append(
            f'<text x="{a}" y="{b}" font-size="{size}" fill="{color}">{escape(str(s))}</text>'
        )

    def shape(g, c, alpha=1):
        if g.is_empty:
            return
        if hasattr(g, "geoms"):
            for v in g.geoms:
                shape(v, c, alpha)
            return
        if g.geom_type not in ("Polygon", "LineString"):
            return
        pts = " ".join(
            "%.2f,%.2f" % xy(v)
            for v in (g.exterior.coords if g.geom_type == "Polygon" else g.coords)
        )
        if g.geom_type == "Polygon":
            out.append(
                f'<polygon points="{pts}" fill="{c}" opacity="{alpha}" stroke="#456053" stroke-width=".8"/>'
            )
        else:
            out.append(
                f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"/>'
            )

    def arrow(a, b):
        u, v = xy(a)
        w, z = xy(b)
        angle = atan2(z - v, w - u)
        out.append(
            f'<line x1="{u}" y1="{v}" x2="{w}" y2="{z}" stroke="#ae482f" stroke-width="6"/>'
        )
        tail = " ".join(
            f"{w - 22 * cos(angle + d)},{z - 22 * sin(angle + d)}"
            for d in (-0.46, 0.46)
        )
        out.append(f'<polygon points="{w},{z} {tail}" fill="#ae482f"/>')

    notes = []
    colors = ["#ca6946", "#9db480", "#dbaf62", "#498378"]
    out.append(
        '<clipPath id="map"><rect x="10" y="15" width="790" height="810"/></clipPath><g clip-path="url(#map)">'
    )
    for line in range(35, 800, 66):
        out.append(
            f'<path d="M{line} 20V840 M12 {line}H798" stroke="#dfdfd2" stroke-width="1"/>'
        )
    shape(affinity.translate(site, 9 / scale, -12 / scale), "#68766b", 0.17)
    shape(site, "#e3e7db")
    if kind == "context3":
        notes = ir.analysis_notes[kind]
        out.append('<rect x="10" y="15" width="790" height="810" fill="#f6f4ed"/>')
        text(46, 88, "概念生成   /   从平面到场所", 32)
        mini_scale = 0.28
        for j, (label, types) in enumerate(
            [
                ("铺装定形", ("paving",)),
                ("路径串联", ("paving", "path")),
                ("围合停留", ("paving", "path", "seat", "structure")),
            ]
        ):
            xx = 22 + 260 * j
            out.append(
                f'<rect x="{xx}" y="160" width="240" height="365" fill="#e7ebe1"/>'
            )
            text(xx + 15, 212, f"0{j + 1}  {label}", 24)
            out.append(f'<g transform="translate({xx + 7} 245) scale({mini_scale})">')
            shape(site, "#cedcc4")
            for e, g in group(*types):
                shape(g, ir.materials[e.material_id])
            out.append("</g>")
        scale *= mini_scale
        text(46, 603, "概念关键词", 28, "#a85635")
        words = [n.split()[0] for n in notes[1:4] if n.strip()]
        for j, word in enumerate(words):
            text(46 + j * 249, 688, word, min(34, 214 / len(word)))
    elif context:
        require(ir.existing_features, "缺现状数据")
        labels = set()
        for f in ir.existing_features:
            if "points" in f:
                shape(LineString(f["points"]), "#91998b")
            elif "point" in f and focus.buffer(2).covers(Point(f["point"])):
                label = f["label"]
                if label == "VEG":
                    shape(Point(f["point"]).buffer(0.55), "#497e58")
                elif len(label) > 1 and label not in labels:
                    labels.add(label)
                    text(*xy(f["point"]), label, 23, "#a34029")
        shape(site, "#cc7038", 0.22)
        notes = [
            f"轮廓 {site.area:.1f} 平方米",
            "灰线  底图线划",
            "绿点  植被块插入点",
            "橙色  设计范围",
        ] + (
            ["邻里步行联系待查", "无路网服务半径证据"]
            if kind == "context0"
            else ir.analysis_notes.get(kind, ["缺现场照片"])
        )
    else:
        show = {
            "plan": ["paving", "path", "structure", "plant", "seat", "light"],
            "detail": ["paving", "path", "structure", "plant", "seat", "light"],
            "paving": ["path", "paving"],
            "planting": ["plant"],
            "green": ["plant"],
            "lighting": ["light"],
            "traffic": ["path"],
            "human": ["seat", "path"],
            "ecology": ["plant"],
            "context2": ["seat", "path"],
            "elevation_data": ["path"],
            "sight": ["structure", "seat"],
            "sunwind": ["plant", "structure"],
            "zoning": ["zone"],
        }[kind]
        require(group(*show), "缺少对应设计实体")
        for e, g in entities:
            if e.type == "zone":
                continue
            if e.type not in show and e.type not in ("path", "seat"):
                continue
            c = ir.materials[e.material_id] if e.type in show else "#d0d3c9"
            if e.type in ("plant", "structure", "seat"):
                shape(
                    affinity.translate(g, e.height * 0.21, -e.height * 0.26),
                    "#26392d",
                    0.22,
                )
            shape(g, c)
            if (
                e.type == "plant"
                and e.radius > 1
                and kind in ("plan", "green", "planting", "detail")
            ):
                rng = random.Random(e.stable_id)
                for _ in range(52):
                    a = rng.uniform(0, 6.283)
                    k = e.radius * rng.uniform(0.16, 0.91)
                    u, v = xy((g.centroid.x + cos(a) * k, g.centroid.y + sin(a) * k))
                    fill = rng.choice(["#fffac6", "#173526", "#fcffcb"])
                    out.append(
                        f'<circle cx="{u:.2f}" cy="{v:.2f}" r="{scale * e.radius * rng.uniform(0.04, 0.21):.2f}" fill="{fill}" opacity=".24"/>'
                    )
            if e.type == "plant" and e.radius > 1:
                shape(g.buffer(-e.radius * 0.23), "#c5d48d", 0.36)
                shape(g.centroid.buffer(0.085), "#274b38")
        if kind in ("context2", "human"):
            for j, (_, g) in enumerate(seats):
                area = g.buffer(0.8 if kind == "human" else 1.5)
                shape(area, colors[j % 4] if kind == "context2" else "#608d87", 0.47)
                shape(g, "#763f29")
            if kind == "context2":
                text(48, 63, "等候与停留范围示意", 24)
            else:
                text(48, 63, "座椅周边 0.8 m 核查带", 24)
        if kind == "traffic":
            for _, g in paths:
                for line in getattr(
                    g.boundary.intersection(site.boundary), "geoms", []
                ):
                    if line.length > 1:
                        shape(line.centroid.buffer(0.54), "#ab4f32")
        if kind == "planting":
            for j, (e, g) in enumerate(plants):
                if e.height > 2:
                    text(*xy(g.centroid.coords[0]), str(j + 1), 26, "#ffffff")
        if kind == "zoning":
            for j, (e, g) in enumerate(group("zone")):
                shape(g, colors[j % 4], 0.82)
                text(*xy(g.centroid.coords[0]), str(j + 1), 44)
                notes.append(
                    f"{j + 1} {e.properties.get('label', e.stable_id)} {g.area:.0f}平方米"
                )
        elif kind in ("traffic", "human", "context2", "sunwind"):
            for e, g in paths:
                points = list(g.minimum_rotated_rectangle.exterior.coords)
                a, b = max(zip(points, points[1:]), key=lambda q: dist(*q))
                u, v = g.centroid.coords[0]
                vec = [(b[i] - a[i]) * 0.43 for i in (0, 1)]
                arrow((u - vec[0], v - vec[1]), (u + vec[0], v + vec[1]))
                notes.append(
                    f"{e.properties.get('label', '通道')} 约 {g.area / dist(a, b):.1f} m 宽"
                )
            if kind == "context2":
                notes += ir.analysis_notes[kind]
            elif kind == "human":
                notes += [f"{len(seats)} 组座位"] + ir.analysis_notes.get(
                    kind, ["通行净宽待复核"]
                )
            elif kind == "sunwind":
                for e, g in group("plant", "structure"):
                    if e.height > 2:
                        shape(
                            affinity.translate(g, -e.height * 0.7, e.height * 0.7),
                            "#31485d",
                            0.32,
                        )
                notes += [
                    "假设太阳高度 45°",
                    "蓝灰  斜向投影示意",
                    "红箭  潜在通风廊道",
                    "无实测风向及北向",
                    "非逐时日照或 CFD",
                ]
            else:
                notes += ["红箭  建议穿行轴", "交汇处减速", "边缘通道接驳待核"]
        elif kind == "sight":
            walls = union_all(
                [
                    g
                    for e, g in group("structure")
                    if e.properties.get("base", 0) < 1.6 < e.height
                ]
            )
            require(ir.views, "缺视点")
            for name, (eye, look) in ir.views.items():
                ray = LineString([eye[:2], look[:2]])
                hit = ray.intersection(walls)
                end = ray.length if hit.is_empty else hit.distance(Point(eye[:2]))
                arrow(eye, ray.interpolate(end).coords[0])
                notes.append(f"{name}   {end:.1f} m")
            notes += ["平面视线至首处遮挡", "按 1.6 m 高构件截面", "未含周边建筑"]
        elif kind == "elevation_data":
            require(len(ir.elevations) > 1, "缺标高")
            for f in ir.elevations:
                u, v = xy(f["point"])
                text(u + 26, v, f"{f['z']:+.2f}", 34, "#a04527")
            for a, b in zip(ir.elevations, ir.elevations[1:]):
                high, low = sorted([a, b], key=lambda v: -v["z"])
                arrow(high["point"], low["point"])
                notes.append(
                    f"纵坡 {100 * (high['z'] - low['z']) / dist(a['point'], b['point']):.2f}%"
                )
            notes += ["设计相对标高 / m", "箭头为高至低", "排水接驳待测"]
        elif kind == "lighting":
            for e, g in lights:
                shape(g.centroid.buffer(2), "#efa943", 0.46)
            notes = [
                f"{len(lights)} 处灯位",
                "暖色  2 m 示意圈",
                "转角引导与入口补光",
                "未测光度，不代表照度",
            ]
        elif kind in ("planting", "green", "ecology"):
            notes = [
                f"{len(trees)} 株乔木",
                f"冠幅投影 {union_all(trees).area:.1f}平方米",
            ] + [
                f"{k}   {v}"
                for k, v in Counter(
                    e.properties.get("species", e.material_id) for e, g in plants
                ).items()
            ]
            if kind == "ecology":
                shape(hard, "#c87854", 0.68)
                notes = [
                    f"硬铺投影 {hard.area:.1f}平方米",
                    f"其余 {site.area - hard.area:.1f}平方米",
                    "乔木遮阴与林下复层",
                    "雨水下渗需土壤试验",
                    "不作径流量推断",
                ]
        elif kind == "detail":
            notes = [
                "座凳与铺装交界",
                f"座面投影 {seats[-1][1].area:.2f}平方米",
                "放大平面 / 非施工图",
            ]
        elif kind == "paving":
            notes = [f"铺装并集 {hard.area:.1f}平方米"] + ir.analysis_notes.get(
                kind, []
            )
        else:
            notes = [
                f"面积 {site.area:.1f}平方米",
                f"周长 {site.length:.1f} m",
                f"乔木 {len(trees)} 株",
                f"灯位 {len(lights)} 处",
                f"座凳 {len(seats)} 组",
            ]
    require(len(notes) <= 9 and all(len(n) <= 16 for n in notes), "图例溢出")
    out.append('</g><rect x="800" y="0" width="400" height="860" fill="#f6f4ed"/>')
    out.append('<rect x="802" y="35" width="374" height="84" fill="#1e433b"/>')
    text(820, 88, item.name[:13], 25, "#faf5e8")
    for j, n in enumerate(notes):
        yy = 180 + j * 62
        out.append(
            f'<path d="M820 {yy + 17}H1170" stroke="#ccd0c2" stroke-width="1.6"/>'
        )
        swatch = colors[j % 4] if kind == "zoning" else "#a85635"
        out.append(
            f'<rect x="819" y="{yy - 16}" width="12" height="15" fill="{swatch}"/>'
        )
        text(842, yy, n, 21 if len(n) > 13 else 24)
    if kind in ("plan", "detail"):
        pins = []
        labels = []
        for idx, typ in enumerate(("path", "seat", "structure", "plant", "light")):
            found = group(typ)
            if not found:
                continue
            options = [xy(g.representative_point().coords[0]) for _, g in found]
            options = [pt for pt in options if 28 < pt[0] < 768 and 28 < pt[1] < 798]
            if not options:
                continue
            x0, y0 = max(
                options, key=lambda pt: min([dist(pt, pos) for pos in pins] or [0])
            )
            if all(dist((x0, y0), pos) > 45 for pos in pins):
                pins.append((x0, y0))
                labels.append(
                    str(idx + 1) + " " + ["园路", "座椅", "构筑物", "植被", "灯具"][idx]
                )
                out.append(
                    f'<circle cx="{x0}" cy="{y0}" r="18" stroke="white" stroke-width="2" fill="#1e433b"/>'
                )
                text(x0 - 6, y0 + 7, idx + 1, 21, "#ffffff")
        text(818, 574, "     ".join(labels[:3]), 22)
        text(818, 620, "     ".join(labels[3:]), 22)
    length = 5 if scale < 50 else 1
    out.append(
        f'<rect x="820" y="712" width="{scale * length}" height="6" fill="#25463f"/>'
    )
    text(820, 750, f"{length} m   /   CAD {ir.boundary_handle}", 22)
    text(820, 805, f"IR {ir.revision}   ·   {ir.source_hash[:10]}", 21)
    write(path, "".join(out) + "</svg>")
