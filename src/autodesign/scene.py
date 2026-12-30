import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

import bmesh  # isort: skip

mode, design, model, *args = (
    sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
)
ir = json.loads(Path(design).read_text("utf8"))
points = ir["site_boundary"]
x, y = zip(*points)
cx, cy = (min(x) + max(x)) / 2, (min(y) + max(y)) / 2
span = max(max(x) - min(x), max(y) - min(y))
ops = bpy.ops


def paint(mat, rgba):
    if not mat.node_tree:
        mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = rgba


if mode == "build":
    ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Sky")
    for e in [
        dict(stable_id="__ground", geometry=points, height=0.02, type="ground"),
        *ir["design_entities"],
    ]:
        pts = [(a - cx, b - cy) for a, b in e["geometry"]]
        h = e["height"]
        if len(pts) == 1:
            a, b = pts[0]
            ops.mesh.primitive_cylinder_add(
                vertices=16,
                radius=min(0.08, e["radius"] / 3),
                depth=h,
                location=(a, b, h / 2),
            )
            bpy.context.object["parent_id"] = e["stable_id"]
            stem = bpy.data.materials.new("stem")
            paint(stem, (0.18, 0.09, 0.04, 1))
            bpy.context.object.data.materials.append(stem)
            if e["type"] == "light":
                ops.object.light_add(type="POINT", location=(a, b, h + 0.1))
                lamp = bpy.context.object.data
                lamp.energy = 68
                lamp.color = (1, 0.54, 0.21)
                lamp.shadow_soft_size = 0.19
            ops.mesh.primitive_ico_sphere_add(
                subdivisions=2, radius=e["radius"] * 0.72, location=(a, b, h)
            )
            if e["type"] == "plant":
                rng = random.Random(e["stable_id"])
                mesh = bpy.context.object.data
                bm = bmesh.new()
                r = e["radius"]
                # Build tapered limbs and leaf sprays around their actual tips.
                branches = bpy.data.curves.new("Branch", "CURVE")
                branches.dimensions = "3D"
                branches.bevel_depth = 0.035 if r > 1 else 0.009
                branches.bevel_resolution = 1
                tree = bpy.data.objects.new("Branches", branches)
                tree["parent_id"] = e["stable_id"]
                tree.location = (a, b, h)
                scene.collection.objects.link(tree)
                branches.materials.append(stem)
                for j in range(15 if r > 1 else 9):
                    az = j * 2.39996
                    axis = Vector(
                        (math.cos(az), math.sin(az), rng.uniform(-0.38, 1.45))
                    ).normalized()
                    start = Vector((0, 0, -min(h * 0.58, r * 0.88)))
                    mid = axis * r * 0.52
                    for _ in range(5):
                        tip = (
                            mid
                            + Vector([rng.uniform(-0.32, 0.32) for _ in range(3)]) * r
                            + axis * r * 0.18
                        )
                        twig = branches.splines.new("POLY")
                        twig.points.add(2)
                        for pt, pos, rad in zip(
                            twig.points, [start, mid, tip], [1.6, 0.62, 0.08]
                        ):
                            pt.co = (*pos, 1)
                            pt.radius = rad
                        for _ in range(145 if r > 1 else 43):
                            v = Vector([rng.gauss(0, 0.134) for _ in range(3)]) * r
                            origin = tip + v
                            t = (
                                v.normalized()
                                * rng.uniform(0.055, 0.125)
                                * min(r, 1.25)
                            )
                            side = t.orthogonal().normalized() * t.length * 0.48
                            bm.faces.new(
                                [bm.verts.new(origin + d) for d in (t, side, -t, -side)]
                            )
                bm.to_mesh(mesh)
                bm.free()
                for face in mesh.polygons:
                    face.use_smooth = True
        else:
            n = len(pts)
            mesh = bpy.data.meshes.new(e["stable_id"])
            mesh.from_pydata(
                [
                    (a, b, z)
                    for z in (e.get("properties", {}).get("base", 0), h)
                    for a, b in pts
                ],
                [],
                [list(reversed(range(n))), list(range(n, 2 * n))]
                + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)],
            )
            obj = bpy.data.objects.new(e["stable_id"], mesh)
            scene.collection.objects.link(obj)
            if e["type"] == "ground":
                obj.location.z = -h
            bpy.context.view_layer.objects.active = obj
        obj = bpy.context.view_layer.objects.active
        obj["stable_id"] = e["stable_id"]
        obj["kind"] = e["type"]
        obj["material_id"] = e.get("material_id", "")
        if e["type"] == "zone":
            obj.hide_render = True
        if e["type"] in ("structure", "seat"):
            bevel = obj.modifiers.new("Edge", "BEVEL")
            bevel.width = 0.012
            bevel.segments = 2
        mat = bpy.data.materials.new(e["stable_id"])
        color = ir["materials"].get(e.get("material_id"), "#bbbba9")
        paint(mat, tuple((v / 255) ** 2.2 for v in bytes.fromhex(color[1:])) + (1,))
        shader = mat.node_tree.nodes["Principled BSDF"]
        if e["type"] == "light":
            shader.inputs["Emission Color"].default_value = (1, 0.5, 0.14, 1)
            shader.inputs["Emission Strength"].default_value = 8
        elif e["type"] in ("structure", "seat", "paving", "path", "plant"):
            nodes = mat.node_tree.nodes
            links = mat.node_tree.links
            noise = nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = 65 if e["type"] == "plant" else 24
            ramp = nodes.new("ShaderNodeValToRGB")
            for stop, f in zip(ramp.color_ramp.elements, (0.48, 1.25)):
                stop.color = tuple(
                    v * f for v in shader.inputs["Base Color"].default_value[:3]
                ) + (1,)
            links.new(noise.outputs["Fac"], ramp.inputs[0])
            links.new(ramp.outputs[0], shader.inputs["Base Color"])
            if (
                e.get("material_id") in ("cream", "brick", "sand")
                or e["type"] == "seat"
            ):
                tex = nodes.new("ShaderNodeTexCoord")
                brick = nodes.new("ShaderNodeTexBrick")
                links.new(tex.outputs["Object"], brick.inputs["Vector"])
                brick.inputs["Scale"].default_value = 1
                brick.inputs["Brick Width"].default_value = (
                    1.5 if e["type"] == "seat" else 0.6
                )
                brick.inputs["Row Height"].default_value = (
                    0.105 if e["type"] == "seat" else 0.3
                )
                brick.inputs["Mortar Size"].default_value = 0.003
                brick.inputs["Mortar"].default_value = (0.075, 0.061, 0.046, 1)
                links.new(ramp.outputs[0], brick.inputs["Color1"])
                brick.inputs["Color2"].default_value = shader.inputs[
                    "Base Color"
                ].default_value
                links.new(brick.outputs["Color"], shader.inputs["Base Color"])
                bump = nodes.new("ShaderNodeBump")
                bump.inputs["Distance"].default_value = 0.004
                links.new(brick.outputs["Fac"], bump.inputs["Height"])
                links.new(bump.outputs["Normal"], shader.inputs["Normal"])
            if e["type"] == "plant":
                trans = nodes.new("ShaderNodeBsdfTranslucent")
                links.new(ramp.outputs[0], trans.inputs["Color"])
                mix = nodes.new("ShaderNodeMixShader")
                mix.inputs[0].default_value = 0.28
                links.new(shader.outputs[0], mix.inputs[1])
                links.new(trans.outputs[0], mix.inputs[2])
                links.new(mix.outputs[0], nodes.get("Material Output").inputs[0])
                shader.inputs["Roughness"].default_value = 0.52
                leaves = nodes.new("ShaderNodeNewGeometry")
                links.new(leaves.outputs["Random Per Island"], ramp.inputs[0])
                ramp.color_ramp.elements[0].color = tuple(
                    v * 0.45 for v in ramp.color_ramp.elements[0].color[:3]
                ) + (1,)
            if e["type"] in ("structure", "seat") or e.get("material_id") == "grass":
                mapping = nodes.new("ShaderNodeVectorMath")
                mapping.operation = "MULTIPLY"
                mapping.inputs[1].default_value = (
                    (1, 1, 1) if e["type"] == "paving" else (0.28, 3.5, 6)
                )
                links.new(
                    nodes.new("ShaderNodeTexCoord").outputs["Object"], mapping.inputs[0]
                )
                links.new(mapping.outputs[0], noise.inputs["Vector"])
                noise.inputs["Scale"].default_value = 12
                grain = nodes.new("ShaderNodeBump")
                grain.inputs["Distance"].default_value = 0.002
                links.new(noise.outputs[0], grain.inputs["Height"])
                links.new(grain.outputs[0], shader.inputs["Normal"])
        obj.data.materials.append(mat)
    # Draw grass blades only on exposed lawn.
    lawn = next(
        (
            e
            for e in ir["design_entities"]
            if e["material_id"] == "grass" and e["type"] == "paving"
        ),
        None,
    )
    if lawn:
        from mathutils.geometry import intersect_point_tri_2d, tessellate_polygon

        rng = random.Random(42)

        def triangles(e):
            pts = [Vector((u - cx, v - cy)) for u, v in e["geometry"]]
            return [tuple(pts[i] for i in tri) for tri in tessellate_polygon([pts])]

        ground = triangles(lawn)
        obstacles = [
            tri
            for e in ir["design_entities"]
            if e["type"] in ("paving", "path") and e != lawn
            for tri in triangles(e)
        ]
        verts = []
        faces = []
        for _ in range(47000):
            u, v = rng.uniform(-span / 2, span / 2), rng.uniform(-span / 2, span / 2)
            pt = Vector((u, v))
            if not any(intersect_point_tri_2d(pt, *tri) for tri in ground):
                continue
            if any(intersect_point_tri_2d(pt, *tri) for tri in obstacles):
                continue
            z = lawn["height"]
            for i in range(3):
                n = len(verts)
                verts.extend(
                    [
                        (u - 0.012, v, z),
                        (u + 0.012, v + 0.014, z),
                        (
                            u + rng.uniform(-0.06, 0.06),
                            v + rng.uniform(-0.06, 0.06),
                            z + rng.uniform(0.028, 0.093),
                        ),
                    ]
                )
                faces.append((n, n + 1, n + 2))
        mesh = bpy.data.meshes.new("Meadow")
        mesh.from_pydata(verts, [], faces)
        blades = bpy.data.objects.new("Meadow", mesh)
        scene.collection.objects.link(blades)
        blades["parent_id"] = lawn["stable_id"]
        turf = bpy.data.materials.new("Turf")
        paint(turf, (0.13, 0.24, 0.043, 1))
        mesh.materials.append(turf)
    if lawn:
        rng = random.Random(16)
        sprigs = bpy.data.curves.new("Flower stems", "CURVE")
        sprigs.dimensions = "3D"
        sprigs.bevel_depth = 0.004
        sprigs.bevel_resolution = 0
        flowerbed = bpy.data.objects.new("Flower stems", sprigs)
        scene.collection.objects.link(flowerbed)
        sprigs.materials.append(turf)
        buds = bmesh.new()
        for e in ir["design_entities"]:
            if e["type"] != "plant" or e["radius"] >= 1:
                continue
            px, py = e["geometry"][0]
            for _ in range(26):
                angle = rng.random() * math.tau
                vec = Vector((math.cos(angle), math.sin(angle), 0))
                base = Vector((px - cx, py - cy, 0.16)) + vec * 0.29
                tip = (
                    base
                    + vec * rng.uniform(0.03, 0.18)
                    + Vector((0, 0, rng.uniform(0.26, 0.65)))
                )
                stem = sprigs.splines.new("POLY")
                stem.points.add(1)
                stem.points[0].co = (*base, 1)
                stem.points[1].co = (*tip, 1)
                cluster = bmesh.ops.create_icosphere(buds, subdivisions=1, radius=0.023)
                for vert in cluster["verts"]:
                    vert.co.z *= 2
                    vert.co += tip
        mesh = bpy.data.meshes.new("Flower heads")
        buds.to_mesh(mesh)
        buds.free()
        flowers = bpy.data.objects.new("Flower heads", mesh)
        scene.collection.objects.link(flowers)
        petals = bpy.data.materials.new("Ivory")
        paint(petals, (0.95, 0.72, 0.37, 1))
        mesh.materials.append(petals)
    ops.mesh.primitive_plane_add(size=span * 5, location=(0, 0, -0.025))
    background = bpy.data.materials.new("Background")
    paint(background, (0.16, 0.19, 0.105, 1))
    bpy.context.object.data.materials.append(background)
    ops.object.light_add(type="SUN", rotation=(0.72, -0.74, 0.32))
    bpy.context.object.data.energy = 4.2
    bpy.context.object.data.angle = 0.075
    bpy.context.object.data.color = (1, 0.83, 0.62)
    ops.object.camera_add()
    scene.camera = bpy.context.object
    scene["origin_xy"] = [cx, cy]
    ops.wm.save_as_mainfile(filepath=str(Path(model).resolve()))
else:
    ops.wm.open_mainfile(filepath=str(Path(model).resolve()), use_scripts=False)
    scene = bpy.context.scene
    if {o.get("stable_id") for o in scene.objects if o.get("stable_id")} != {
        "__ground",
        *(e["stable_id"] for e in ir["design_entities"]),
    }:
        raise ValueError("模型实体缺失")
    if mode == "render":
        view, path = args
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        hero = bool(ir.get("views")) and view not in ("east", "west", "north", "south")
        scene.cycles.samples = 40 if hero else 6
        scene.cycles.adaptive_threshold = 0.045
        scene.cycles.adaptive_min_samples = 6
        scene.view_settings.look = "AgX - Medium High Contrast"
        scene.render.image_settings.color_depth = "16"
        scene.cycles.max_bounces = 3
        scene.cycles.seed = 42
        scene.cycles.use_denoising = True
        scene.render.resolution_x = 1600
        scene.render.resolution_y = 1100
        scene.render.resolution_percentage = 150 if hero else 100
        scene.render.filepath = str(Path(path).resolve())
        scene.world.color = (
            (0.015, 0.02, 0.06) if view == "night" else (0.45, 0.53, 0.64)
        )
        if scene.world.node_tree:
            scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (
                *scene.world.color,
                1,
            )
        if scene.world.node_tree:
            nodes = scene.world.node_tree.nodes
            links = scene.world.node_tree.links
            tex = nodes.new("ShaderNodeTexCoord")
            xyz = nodes.new("ShaderNodeSeparateXYZ")
            links.new(tex.outputs["Generated"], xyz.inputs[0])
            ramp = nodes.new("ShaderNodeValToRGB")
            ramp.color_ramp.elements[0].color = (
                (0.08, 0.1, 0.19, 1) if view == "night" else (1.4, 1.32, 1.12, 1)
            )
            ramp.color_ramp.elements[1].position = 0.48
            ramp.color_ramp.elements[1].color = (
                (0.004, 0.012, 0.04, 1) if view == "night" else (0.24, 0.55, 0.96, 1)
            )
            links.new(xyz.outputs[2], ramp.inputs[0])
            links.new(ramp.outputs[0], nodes["Background"].inputs[0])
            if view != "night":
                sky = nodes.new("ShaderNodeTexSky")
                sky.sun_disc = False
                sky.sun_elevation = 0.43
                sky.sun_rotation = 2.2
                sky.altitude = 50
                links.new(sky.outputs[0], nodes["Background"].inputs[0])
                nodes["Background"].inputs["Strength"].default_value = 0.27
        for o in scene.objects:
            if o.type == "LIGHT" and o.data.type == "SUN" and view == "night":
                o.data.energy = 0.08
            if (
                o.get("kind") == "plant"
                and view == "season"
                and o.get("material_id") not in ("jade", "olive")
            ):
                ramp = next(
                    n for n in o.active_material.node_tree.nodes if n.type == "VALTORGB"
                )
                ramp.color_ramp.elements[0].color = (0.25, 0.045, 0.01, 1)
                ramp.color_ramp.elements[1].color = (1, 0.48, 0.04, 1)
        cam = scene.camera
        sides = {"east": (1, 0), "west": (-1, 0), "north": (0, 1), "south": (0, -1)}
        if view in sides:
            a, b = sides[view]
            cam.data.type = "ORTHO"
            cam.data.ortho_scale = span * 1.18
            cam.location = (a * span * 2, b * span * 2, 1.5)
        elif view == "aerial":
            cam.location = (span * 0.67, -span * 0.88, span * 1.34)
        else:
            cam.location = (
                span * (0.45 if view == "season" else -0.35),
                -span * 1.2,
                2.2,
            )
        target = Vector((0, 0, 1.5))
        if view in ir.get("views", {}):
            eye, look = ir["views"][view]
            cam.location = Vector(eye) - Vector((cx, cy, 0))
            target = Vector(look) - Vector((cx, cy, 0))
        cam.data.lens = 29 if view in ir.get("views", {}) else 35
        cam.data.clip_end = span * 10 + 100
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        if hero and view != "aerial":
            cam.data.dof.use_dof = True
            cam.data.dof.focus_distance = (target - cam.location).length
            cam.data.dof.aperture_fstop = 4
            # Render-only scenery outside the site, never part of CAD or planting counts.
            rng = random.Random(112)
            trees = [
                o
                for o in scene.objects
                if o.get("kind") == "plant" and o.location.z > 2
            ]
            groups = [
                (
                    o,
                    [
                        part
                        for part in scene.objects
                        if part.get("parent_id") == o["stable_id"]
                    ],
                )
                for o in trees
            ]
            for i in range(94 if groups else 0):
                crown, parts = rng.choice(groups)
                angle = i * 2.39996
                offset = (
                    Vector((math.cos(angle), math.sin(angle), 0))
                    * span
                    * rng.uniform(0.84, 1.48)
                )
                scale = rng.uniform(1.25, 2.5)
                for part in [crown, *parts]:
                    obj = bpy.data.objects.new("Illustrative woodland", part.data)
                    obj.location = offset + Vector((0, 0, part.location.z * scale))
                    obj.scale = part.scale * scale
                    obj.rotation_euler.z = angle
                    scene.collection.objects.link(obj)
            for obj in scene.objects:
                if obj.type == "LIGHT" and obj.data.type == "POINT" and view != "night":
                    obj.data.energy = 0
        ops.render.render(write_still=True)
        Path(path).with_suffix(".camera.json").write_text(
            json.dumps(
                dict(
                    view=view,
                    location=list(cam.location),
                    target=list(target),
                    lens=cam.data.lens,
                    projection=cam.data.type,
                    seed=scene.cycles.seed,
                    samples=scene.cycles.samples,
                    resolution=[2400, 1650] if hero else [1600, 1100],
                )
            ),
            encoding="utf8",
        )
