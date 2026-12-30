"""Run only inside Blender."""

import hashlib
import json
import sys
import time
from pathlib import Path

import bpy as B
import bmesh
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio  # noqa: E402

job = json.loads(Path(sys.argv[-1]).read_text())
root = Path(sys.argv[-1]).parent
models = root / "models"
models.mkdir(exist_ok=True)
B.context.preferences.filepaths.save_version = 0


def load(name):
    B.ops.wm.open_mainfile(
        filepath=str(models / (name + ".blend")), load_ui=False, use_scripts=False
    )


def material(key):
    if key in B.data.materials:
        return B.data.materials[key]
    m = B.data.materials.new(key)
    m.use_nodes = True
    tree = m.node_tree
    shader = tree.nodes.get("Principled BSDF")
    color = [
        (c / 255) ** 2.2
        for c in bytes.fromhex(job["palette"]["green" if key == "lawn" else key])
    ] + [1]
    m.diffuse_color = color
    studio.surface(m, key)
    if key in ("oak", "floor", "linen", "sofa", "stone", "wall", "green", "leaf"):
        noise = tree.nodes.new("ShaderNodeTexNoise")
        grain = key in ("oak", "floor")
        textile = key in ("linen", "sofa")
        noise.inputs["Scale"].default_value = 4 if grain else 115 if textile else 12
        noise.inputs["Detail"].default_value = 4
        coord = tree.nodes.new("ShaderNodeTexCoord")
        mapping = tree.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (14, 1, 0.75) if grain else (1, 1, 1)
        tree.links.new(coord.outputs["Object"], mapping.inputs[0])
        tree.links.new(mapping.outputs[0], noise.inputs[0])
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        strength = 0.32 if grain else 0.06 if key == "wall" else 0.18
        for e, k in zip(ramp.color_ramp.elements, (1 - strength, 1 + strength)):
            e.color = [v * k for v in color[:3]] + [1]
        tree.links.new(noise.outputs["Fac"], ramp.inputs[0])
        tree.links.new(ramp.outputs[0], shader.inputs["Base Color"])
        bump = tree.nodes.new("ShaderNodeBump")
        bump.inputs["Distance"].default_value = 0.001 if textile else 0.002
        bump.inputs["Strength"].default_value = 0.23 if textile else 0.12
        tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        tree.links.new(bump.outputs[0], shader.inputs["Normal"])
    return m


def build(name, parts):
    B.ops.wm.read_factory_settings(use_empty=True)
    scene = B.context.scene
    cols = {}
    for i, (floor, kind, mat, x, y, z, X, Y, Z) in enumerate(parts):
        key = floor + "_" + kind
        if key not in cols:
            cols[key] = B.data.collections.new(key)
            scene.collection.children.link(cols[key])
        id = f"{i:04}_{key}"
        mesh = B.data.meshes.new(id)
        curved = job.get("domain") and kind.startswith(("sphere_", "cylinder_"))
        if curved:
            bm = bmesh.new()
            if kind.startswith("sphere_"):
                bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.5)
            else:
                bmesh.ops.create_cone(
                    bm,
                    cap_ends=True,
                    cap_tris=False,
                    segments=48,
                    radius1=0.5,
                    radius2=0.5,
                    depth=1,
                )
            bmesh.ops.scale(
                bm,
                vec=((X - x) / 1000, (Y - y) / 1000, (Z - z) / 1000),
                verts=list(bm.verts),
            )
            for face in bm.faces:
                face.smooth = len(face.verts) <= 4
            bm.to_mesh(mesh)
            bm.free()
        else:
            verts = [
                (
                    (u - (x + X) / 2) / 1000,
                    (v - (y + Y) / 2) / 1000,
                    (low - (z + Z) / 2) / 1000,
                )
                for low in [z, Z]
                for u, v in [(x, y), (X, y), (X, Y), (x, Y)]
            ]
            mesh.from_pydata(
                verts,
                [],
                [
                    (3, 2, 1, 0),
                    (4, 5, 6, 7),
                    (0, 1, 5, 4),
                    (1, 2, 6, 5),
                    (2, 3, 7, 6),
                    (3, 0, 4, 7),
                ],
            )
        obj = B.data.objects.new(id, mesh)
        cols[key].objects.link(obj)
        obj.location = studio.world_point(
            job, ((x + X) / 2000, (y + Y) / 2000, (z + Z) / 2000)
        )
        for k, val in dict(
            component_id=id, floor_id=floor, room_id=kind, mat_id=mat
        ).items():
            obj[k] = val
        mesh.materials.append(
            material("white" if name == "base" else studio.surface_key(job, kind, mat))
        )
        if name != "base":
            studio.edges(obj, mat, kind, min(X - x, Y - y, Z - z) / 1000)
    studio.cycles_defaults(scene)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    studio.daylight(scene, job)
    if name != "base" and any(p[1] == "terrain" for p in parts):
        studio.site_surface(material("ground"), job, parts)
    for x, y, z, size in job["lights"]:
        B.ops.object.light_add(type="AREA", location=studio.world_point(job, (x, y, z)))
        lamp = B.context.object.data
        lamp.energy = size * 55
        lamp.size = min(2, size / 3)
        lamp.color = (1, 0.79, 0.58)
    if name != "base":
        visible = [p for p in parts if p[0] != "site"]
        lo = Vector([min(p[k] for p in visible) / 1000 for k in (3, 4, 5)])
        hi = Vector([max(p[k] for p in visible) / 1000 for k in (6, 7, 8)])
        scale = max(hi - lo)
        center = Vector(studio.world_point(job, (lo + hi) / 2))
        for offset, tint, power in [
            ((-0.65, -0.85, 1.2), (1, 0.85, 0.7), 32),
            ((0.75, 0.5, 0.8), (0.69, 0.84, 1), 48),
        ]:
            B.ops.object.light_add(
                type="AREA",
                location=center + Vector(studio.world_point(job, offset)) * scale,
            )
            fill = B.context.object
            fill.rotation_euler = (
                (center - fill.location).to_track_quat("-Z", "Y").to_euler()
            )
            fill.data.energy = power * scale**2 * (1 if job.get("domain") else 0.28)
            fill.data.size = scale * 0.72
            fill.data.color = tint
            fill["studio"] = True
    B.ops.object.camera_add()
    scene.camera = B.context.object
    setview(scene, job["default"])
    if name != "base":
        for area in B.context.screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_perspective = "CAMERA"
                space.overlay.show_overlays = False
                studio.material_preview(space)
    B.ops.wm.save_as_mainfile(filepath=str(models / (name + ".blend")))
    if name in ["base", "house"]:
        B.ops.export_scene.gltf(
            filepath=str(models / (name + ".glb")),
            export_extras=True,
            export_apply=True,
        )


def setview(scene, v):
    cam = scene.camera
    cam.location = studio.world_point(job, v["pos"])
    cam.data.clip_start = 0.001
    cam.data.clip_end = 1200
    cam.rotation_euler = (
        (Vector(studio.world_point(job, v["target"])) - cam.location)
        .to_track_quat("-Z", "Y")
        .to_euler()
    )
    if v.get("mode") in ("plan", "axon") and not job.get("domain"):
        # Check the actual camera basis after Blender resolves its transform.
        B.context.view_layer.update()
        camera_axes = cam.matrix_world.to_3x3()
        if (
            v.get("paper_y_down", False) != job.get("paper_y_down", False)
            or camera_axes[0][0] <= 0
            or camera_axes[1][1] <= 0
            or camera_axes[2][2] <= 0
            or camera_axes.determinant() <= 0
        ):
            raise ValueError("平面投影方向异常，已停止出图")
    cam.data.lens = v.get("lens", 38)
    cam.data.type = "ORTHO" if "ortho" in v else "PERSP"
    if "ortho" in v:
        cam.data.ortho_scale = v["ortho"]
    night = v.get("night", False)
    studio.set_sky(scene, B.data.objects["Daylight"].data, night)
    cut = v.get("cut")
    scene.render.film_transparent = bool(cut)
    for o in scene.objects:
        if o.type == "LIGHT" and o.data.type == "AREA":
            o.hide_render = (
                bool(cut) and not job.get("domain") or (night and bool(o.get("studio")))
            )
        if o.type != "MESH":
            continue
        fid, kind = o["floor_id"], o["room_id"]
        if "rest_z" not in o:
            o["rest_z"] = o.location.z
        o.location.z = o["rest_z"]
        o.scale.z = 1
        o.hide_render = False
        if cut:
            o.hide_render = kind in ("roof", "bands", "portal", "fins", "header") or (
                fid != cut and not (kind == "stair" and fid == v["lower"])
            )
            if fid == cut and (
                kind.startswith(("wall", "window", "door")) or kind == "sill"
            ):
                z0 = o.location.z - o.data.vertices[4].co.z
                z1 = min(
                    o.location.z + o.data.vertices[4].co.z,
                    v["level"] + (1.05 if v["mode"] == "plan" else 1.38),
                )
                if z1 <= z0:
                    o.hide_render = True
                else:
                    o.location.z = (z1 + z0) / 2
                    o.scale.z = (z1 - z0) / (2 * o.data.vertices[4].co.z)
    scene.view_settings.exposure = v.get("exposure", 1 if night else 0)


def verify(name):
    result = {}
    for ext in ["blend", "glb"]:
        if ext == "blend":
            load(name)
        else:
            B.ops.wm.read_factory_settings(use_empty=True)
            B.ops.import_scene.gltf(filepath=str(models / (name + ".glb")))
        B.context.view_layer.update()
        result[ext] = {
            o.get("component_id", o.name): [
                *(round(c * 1000, 2) for c in o.location),
                *(round(c * 1000, 2) for c in o.dimensions),
                len(o.data.materials),
            ]
            for o in B.context.scene.objects
            if o.type == "MESH"
        }
    (models / (name + ".check.json")).write_text(json.dumps(result))


for name, task in job["tasks"].items():
    if task.get("build"):
        build(name, task["build"])
    if task.get("verify"):
        verify(name)
    if task.get("views"):
        load(name)
        scene = B.context.scene
        for file, v in task["views"].items():
            start = time.time()
            setview(scene, v)
            scene.cycles.samples = v["samples"]
            scene.render.resolution_x, scene.render.resolution_y = v["size"]
            path = root / file
            path.parent.mkdir(exist_ok=True, parents=True)
            scene.render.filepath = str(path)
            B.ops.render.render(write_still=True)
            path.with_suffix(".json").write_text(
                json.dumps(
                    dict(
                        view=v,
                        device=scene.cycles.device,
                        seed=scene.cycles.seed,
                        scene=hashlib.sha256(
                            Path(B.data.filepath).read_bytes()
                        ).hexdigest(),
                        seconds=time.time() - start,
                    )
                )
            )
