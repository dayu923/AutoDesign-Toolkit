"""Executed by Blender CLI in a fresh foreground instance."""

import math
import json
import sys
import time
import traceback
from pathlib import Path
import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
import gpu
from gpu_extras.presets import draw_texture_2d
import bmesh
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio  # noqa: E402

folder = Path(sys.argv[-2])
session = sys.argv[-1]
job = json.loads(Path(sys.argv[-3]).read_text())
parts = job["tasks"]["house"]["build"]
bpy.context.preferences.view.show_splash = False
scene = bpy.context.scene
for obj in list(scene.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
floor_ids = list(dict.fromkeys(p[0] for p in parts if p[0] != "site"))
base_count = len(job["tasks"]["base"]["build"])


def phase(i):
    floor, kind = parts[i][:2]
    if job.get("domain"):
        return (int(i >= base_count), floor + " / " + kind.split("_", 1)[-1])
    if floor == "site":
        return (10000, "Site")
    if kind == "roof":
        return (10001, "Roof")
    if i >= base_count and kind in ("portal", "bands", "fins"):
        return (10002, "Facade")
    step = (
        0
        if kind == "slab"
        else 1
        if kind.startswith("wall")
        else 3
        if kind == "stair"
        else 2
        if i < base_count
        else 4
    )
    return (
        floor_ids.index(floor) * 5 + step,
        floor + " / " + ["Slab", "Walls", "Doors + Windows", "Stair", "Interior"][step],
    )


order = sorted(range(len(parts)), key=lambda i: phase(i)[0])
state = dict(
    session=session,
    ack=session,
    state="drawing",
    count=0,
    total=len(parts),
    stage="Starting",
)
material_view = sys.argv[-4] != "solid"
state["shading"] = "MATERIAL" if material_view else "SOLID"
collections = {}
palette = job["palette"].copy()
if job.get("domain") == "landscape":
    palette["lawn"] = palette["green"]
for name, color in palette.items():
    mat = bpy.data.materials.new("AD_" + name)
    mat.diffuse_color = [(c / 255) ** 2.2 for c in bytes.fromhex(color)] + [1]
    mat.use_nodes = True
    studio.surface(mat, name)
    if name == "ground":
        studio.site_surface(mat, job, parts)
    if name in ("floor", "oak", "stone"):
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(folder / (name + ".png")))
        mat.node_tree.nodes.active = node
        shader = mat.node_tree.nodes["Principled BSDF"]
        mat.node_tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
        bump = mat.node_tree.nodes.new("ShaderNodeBump")
        bump.inputs["Distance"].default_value = 0.002
        bump.inputs["Strength"].default_value = 0.23
        mat.node_tree.links.new(node.outputs["Color"], bump.inputs["Height"])
        mat.node_tree.links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    if material_view:
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        base = nodes["Principled BSDF"].inputs["Base Color"]
        occlusion = nodes.new("ShaderNodeAmbientOcclusion")
        occlusion.inputs["Distance"].default_value = min(
            0.34, max(max(p[6:]) for p in parts if p[0] != "site") / 9000
        )
        # Bound screen-space shading so unlit corners retain their albedo.
        tint = nodes.new("ShaderNodeMixRGB")
        tint.blend_type = "MULTIPLY"
        tint.inputs[0].default_value = 0.36
        if base.is_linked:
            links.new(base.links[0].from_socket, tint.inputs[1])
        else:
            tint.inputs[1].default_value = base.default_value
        links.new(occlusion.outputs["AO"], tint.inputs[2])
        links.new(tint.outputs[0], base)
    if name == "glass" and material_view:
        shader = mat.node_tree.nodes["Principled BSDF"]
        shader.inputs["Transmission Weight"].default_value = 0.0
        shader.inputs["Metallic"].default_value = 0.15

areas = [a for a in bpy.context.screen.areas if a.type == "VIEW_3D"]
slabs = [p for p in parts if p[1] == "slab"] or parts
W = max(p[6] for p in slabs) / 1000
D = max(p[7] for p in slabs) / 1000
H = max(p[8] for p in parts) / 1000


if material_view:
    sun = studio.daylight(scene, job)
    # Only the exterior needs long shadows. Open floors use short contact shading.
    scene.eevee.use_shadows = True
    sun.use_shadow = bool(job.get("domain"))
    scene.eevee.use_shadow_jitter_viewport = False
    scene.eevee.taa_samples = 16
    scene.render.filter_size = 0.85
    scene.view_settings.exposure = 0.0


def focus(final=False):
    for area in areas:
        space = area.spaces.active
        overlay = space.overlay
        overlay.show_overlays = True
        overlay.show_cursor = False
        overlay.show_floor = False
        overlay.show_axis_x = False
        overlay.show_axis_y = False
        overlay.show_text = False
        overlay.show_extras = False
        overlay.show_outline_selected = False
        overlay.show_object_origins = False
        space.show_region_ui = False
        space.show_gizmo = False
        space.show_region_toolbar = False
        space.shading.type = "SOLID"
        space.shading.color_type = "TEXTURE"
        space.shading.studio_light = "studio.sl"
        space.shading.show_object_outline = False
        space.shading.show_specular_highlight = True
        space.shading.background_type = "VIEWPORT"
        space.shading.background_color = (0.105, 0.118, 0.136)
        space.shading.show_backface_culling = False
        space.shading.show_cavity = True
        space.shading.cavity_type = "BOTH"
        space.shading.cavity_ridge_factor = 0.38
        space.shading.cavity_valley_factor = 1.45
        scene.display.matcap_ssao_distance = min(0.48, max(W, D, H) * 0.05)
        scene.display.matcap_ssao_samples = 32
        space.shading.show_shadows = False
        if material_view:
            studio.material_preview(space)
        region = space.region_3d
        region.view_perspective = "ORTHO"
        region.view_distance = max(W, D, H) * 1.55
        region.view_location = studio.world_point(
            job, (W / 2, D / 2, H * 0.43 if final else H * 0.23)
        )
        region.view_rotation = Vector(
            (-0.78, 1, -0.56 if final else -1.65)
        ).to_track_quat("-Z", "Y")


pointer = bpy.data.images.load(str(folder / "pointer.png"))
anchors = []
for idx in order:
    floor, kind, mat, x, y, z, X, Y, Z = parts[idx]
    loc = Vector(((x + X) / 2000, (y + Y) / 2000, Z / 1000))
    if kind.startswith("wall"):
        if X - x > Y - y:
            loc.x = (X - 60) / 1000
        else:
            loc.y = (Y - 60) / 1000
    anchors.append(Vector(studio.world_point(job, loc)))


def marker():
    ctx = bpy.context
    if ctx.region_data is None or state["state"] == "complete":
        return
    unit = max(0.53, ctx.region.width / 2450)
    tips = []
    arrows = []

    def project(v):
        return location_3d_to_region_2d(ctx.region, ctx.region_data, v)

    for lane in range(studio.lanes(len(order))):
        route = studio.motion(progress, len(order), lane)
        if not route:
            continue
        start, end, u, arc, amount = route
        a, b = project(anchors[start]), project(anchors[end])
        if a is None or b is None:
            continue
        delta = b - a
        tip = a + delta * u + Vector((-delta.y, delta.x)) * arc
        if not (8 < tip.x < ctx.region.width - 8 and 8 < tip.y < ctx.region.height - 8):
            continue
        if tips:
            distance = min((tip - other).length for other in tips) / unit
            amount *= min(1, max(0, (distance - 29) / 39))
        if amount < 0.18:
            continue
        tips.append(tip)
        arrows.append(
            (
                tip,
                pointer,
                amount * (48 if not lane else 42),
            )
        )
    gpu.state.blend_set("ALPHA")
    try:
        for pt, sprite, width in reversed(arrows):
            size = width * unit
            draw_texture_2d(
                gpu.texture.from_image(sprite),
                (pt.x - size * 0.09, pt.y - size * 0.91),
                size,
                size,
            )
    finally:
        gpu.state.blend_set("NONE")
    state["pointers"] = len(arrows)
    state["screen"] = [list(tip) for tip in tips]
    state["viewport"] = [
        ctx.region.x,
        ctx.region.y,
        ctx.region.width,
        ctx.region.height,
    ]
    state["drawn"] = sample


bpy.types.SpaceView3D.draw_handler_add(marker, (), "WINDOW", "POST_PIXEL")
focus()
scene.frame_start = 1
scene.frame_end = len(parts) + 1
scene.render.fps = 10
scene.frame_set(1)


def add(i, frame):
    f, k, m, x, y, z, X, Y, Z = parts[i]
    group = phase(i)[1]
    if group not in collections:
        col = bpy.data.collections.new(group)
        scene.collection.children.link(col)
        collections[group] = col
    name = f"{i:04}_{f}_{k}"
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    if job.get("domain") and k.startswith("sphere_"):
        bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.5)
    elif job.get("domain") and k.startswith("cylinder_"):
        bmesh.ops.create_cone(
            bm, cap_ends=True, segments=48, radius1=0.5, radius2=0.5, depth=1
        )
    elif m == "green" and not job.get("domain"):
        for n in range(15):
            verts = bmesh.ops.create_icosphere(
                bm, subdivisions=2, radius=0.205 if n else 0.32
            )["verts"]
            bmesh.ops.translate(
                bm,
                verts=verts,
                vec=(
                    0.24 * math.sin(n * 2.4),
                    0.24 * math.cos(n * 2.4),
                    0.23 * math.sin(n * 1.56),
                ),
            )
        for face in bm.faces:
            face.smooth = True
    else:
        bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(
        bm, vec=((X - x) / 1000, (Y - y) / 1000, (Z - z) / 1000), verts=list(bm.verts)
    )
    if k.startswith(("sphere_", "cylinder_")):
        for face in bm.faces:
            face.smooth = len(face.verts) <= 4
    if m in ("floor", "oak", "stone"):
        bm.normal_update()
        uv = bm.loops.layers.uv.new()
        for face in bm.faces:
            axis = max(range(3), key=lambda i: abs(face.normal[i]))
            axes = [i for i in range(3) if i != axis]
            for loop in face.loops:
                loop[uv].uv = [loop.vert.co[i] / 3.2 for i in axes]
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collections[group].objects.link(obj)
    obj.location = studio.world_point(
        job, ((X + x) / 2000, (Y + y) / 2000, (Z + z) / 2000)
    )
    obj["component_id"] = name
    obj["floor_id"] = f
    obj.data.materials.append(bpy.data.materials["AD_" + studio.surface_key(job, k, m)])
    if not (m == "green" and not job.get("domain")):
        studio.edges(obj, m, k, min(X - x, Y - y, Z - z) / 1000)
    obj.scale = (1, 1, 0) if k.startswith("wall") else (0, 0, 0)
    obj.keyframe_insert(data_path="scale", frame=frame - 1)
    obj.scale = (1, 1, 1)
    obj.keyframe_insert(data_path="scale", frame=frame)


def command(action):
    global sample, progress

    if action == "replay":
        sample = 0
        state.update(captured=0, drawn=-1)
        progress = 0
        if recording:
            (folder / "cursor.jsonl").write_text("")
        state.update(count=0, state="drawing")
        scene.frame_set(1)
        focus()
    elif action == "pause":
        state["state"] = "paused"
    elif action == "resume":
        state["state"] = "drawing"


class DrawAction(bpy.types.Operator):
    bl_idname = "autodesign.control"
    bl_label = "AutoDesign"
    action: bpy.props.StringProperty()

    def execute(self, context):
        command(self.action)
        return {"FINISHED"}


def header(self, context):
    row = self.layout.row(align=True)
    row.label(
        text=f"AutoDesign  /  MCP     {state['stage']}   {state['count']} / {len(parts)}"
    )
    if state["state"] != "complete":
        pause = state["state"] == "drawing"
        row.operator(
            "autodesign.control",
            text="Pause" if pause else "Resume",
            icon="PAUSE" if pause else "PLAY",
        ).action = "pause" if pause else "resume"
    row.operator(
        "autodesign.control", text="Replay", icon="FILE_REFRESH"
    ).action = "replay"


bpy.utils.register_class(DrawAction)
bpy.types.VIEW3D_HT_header.prepend(header)
built = 0
recording = folder.parent.name == "takes"
sample = 0
progress = 0.0
# Keep a separate sampling clock so even five-piece products move continuously.
samples = max(360, len(order)) if recording else max(240, len(order) * 4)
state.update(samples=samples, drawn=-1)
if recording:
    state["take"] = folder.name
    scene.render.image_settings.file_format = "PNG"


def orbit(i):
    t = i / samples
    settle = max(0, min(1, (t - 0.72) / 0.28))
    settle = settle**2 * (3 - 2 * settle)
    angle = 0.45 + 0.25 * math.sin(2 * math.pi * t) - 0.24 * settle
    for area in areas:
        region = area.spaces.active.region_3d
        region.view_location = (W / 2, D * (0.5 - 0.08 * settle), H * (0.20 + 0.22 * t))
        zoom = math.exp(-(((t - 0.30) / 0.105) ** 2))
        region.view_distance = max(W, D, H) * (1.52 - 0.35 * settle - 0.40 * zoom)
        region.view_location.x += zoom * W * 0.12
        if not job.get("domain"):
            region.view_location = (
                W * (0.5 + 0.17 * zoom),
                D * (0.50 - 0.24 * settle),
                H * (0.13 + 0.34 * t),
            )
            region.view_distance = max(W, D, H) * (1.68 - 0.7 * settle - 0.86 * zoom)
            angle = 0.64 + 0.28 * math.sin(t * math.pi * 1.32) - 0.19 * settle
        if job.get("paper_y_down"):
            # Stay on the plan side of the model even during the final orbit.
            theta = 0.04 + 0.43 * math.sin(t * math.pi * 1.17) ** 2 + 0.45 * settle
            region.view_location = (
                W * (0.5 + 0.115 * zoom),
                -D * 0.50,
                H * (0.16 + 0.27 * t),
            )
            region.view_distance = max(W, D, H) * (
                1.99 - 0.56 * zoom - 0.48 * settle - 0.21 * t * (1 - settle)
            )
            region.view_rotation = Vector(
                (math.sin(theta), math.cos(theta), -2.65 + 2.09 * settle)
            ).to_track_quat("-Z", "Y")
            continue
        region.view_rotation = Vector((-angle, 1, -1.9 + 1.49 * settle)).to_track_quat(
            "-Z", "Y"
        )


def report():
    state.update(heartbeat=time.time(), meshes=built)
    temp = folder / (session + ".tmp")
    temp.write_text(json.dumps(state))
    temp.replace(folder / "status.json")


def tick():
    global built, sample, progress, recording
    if not folder.is_dir():
        return None
    try:
        if recording and sample and state.get("captured", 0) != sample:
            if state["drawn"] != sample:
                for area in areas:
                    area.tag_redraw()
                return 0.02
            with bpy.context.temp_override(
                window=bpy.context.window_manager.windows[0]
            ):
                bpy.ops.screen.screenshot(filepath=str(folder / f"{sample:04}.png"))
            with (folder / "cursor.jsonl").open("a") as log:
                print(
                    json.dumps(
                        [sample, state["active"], state["cursor_m"], state["screen"]]
                    ),
                    file=log,
                )
            state["captured"] = sample
            if sample == samples:
                recording = False
        path = folder / "command.json"
        if path.exists():
            cmd = json.loads(path.read_text())
            if cmd["session"] == session and cmd["token"] != state["ack"]:
                command(cmd["action"])
                state["ack"] = cmd["token"]
        delay = 0.24
        if state["state"] == "drawing":
            if sample < samples:
                sample += 1
                progress = (sample - 1) * (len(order) - 1) / (samples - 1)
                index = int(progress)
                i = order[index]
                if state["count"] != index + 1:
                    stage = phase(i)[1]
                    if material_view and not job.get("domain"):
                        sun.use_shadow = phase(i)[0] >= 10000
                    if stage == "Roof" and not recording:
                        focus(True)
                    if index == built:
                        add(i, index + 2)
                        built += 1
                    scene.frame_set(index + 2)
                    obj = bpy.data.objects[f"{i:04}_{parts[i][0]}_{parts[i][1]}"]
                    layer = bpy.context.view_layer
                    if layer.objects.active:
                        layer.objects.active.select_set(False)
                    layer.objects.active = obj
                    obj.select_set(True)
                    scene.cursor.location = anchors[index]
                    state.update(
                        active=obj.name,
                        cursor_m=list(anchors[index]),
                        count=index + 1,
                        stage=stage,
                    )
                if recording:
                    orbit(sample)
                delay = (0.082 if material_view else 0.038) if recording else 1 / 30
                if material_view and sample == 1:
                    delay = 2.0
            else:
                state.update(state="complete", stage="Complete", pointers=0, screen=[])
                if "take" not in state:
                    focus(True)
        for area in areas:
            area.tag_redraw()
        report()
        return delay
    except Exception:
        state.update(state="error", error=traceback.format_exc())
        report()
        return None


report()
bpy.app.timers.register(tick, first_interval=1)
