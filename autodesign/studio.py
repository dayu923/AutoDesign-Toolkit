"""Shared surface settings and deterministic, world-anchored pointer timing."""

from math import sin, pi

# Linear roughness, metalness, clear coat.
SURFACES = {
    "metal": (0.24, 0.88, 0.17),
    "trim": (0.31, 0.48, 0.20),
    "glass": (0.085, 0, 0.4),
    "water": (0.115, 0.14, 0.4),
    "ceramic": (0.225, 0, 0.35),
    "accent": (0.32, 0.08, 0.27),
    "oak": (0.36, 0, 0.14),
    "floor": (0.42, 0, 0.12),
    "stone": (0.40, 0, 0.08),
    "wall": (0.74, 0, 0),
    "linen": (0.82, 0, 0),
    "sofa": (0.78, 0, 0),
    "green": (0.56, 0, 0.05),
    "leaf": (0.48, 0, 0.08),
}


def surface(mat, key):
    rough, metal, coat = SURFACES.get(key, (0.52, 0, 0))
    mat.roughness, mat.metallic = rough, metal
    inputs = mat.node_tree.nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = mat.diffuse_color
    inputs["Roughness"].default_value = rough
    inputs["Metallic"].default_value = metal
    inputs["Coat Weight"].default_value = coat
    if key == "lawn":
        grass(mat, mat.node_tree.nodes.new("ShaderNodeNewGeometry").outputs["Position"])
    if key in ("linen", "sofa"):
        inputs["Sheen Weight"].default_value = 0.28
    if key == "glass":
        inputs["Transmission Weight"].default_value = 0.72


def edges(obj, key, kind, span):
    if kind.startswith(("sphere_", "wall", "slab", "box_slab")) or kind in (
        "terrain",
        "header",
        "sill",
    ):
        return
    cap = {
        "linen": 0.09,
        "sofa": 0.1,
        "ceramic": 0.036,
        "green": 0.075,
        "oak": 0.009,
        "wall": 0.002,
    }.get(key, 0.006)
    mod = obj.modifiers.new("Edge highlight", "BEVEL")
    mod.width = min(cap, span * (0.32 if key in ("linen", "sofa", "green") else 0.09))
    mod.segments = 4
    mod.harden_normals = True
    obj.modifiers.new("Surface normals", "WEIGHTED_NORMAL")


def lanes(total):
    # Each lane visits actual component indices in build order, finishing
    # at the latest site. A short job only needs a few pointers.
    return min(15, max(1, (total + 1) // 2))


def motion(progress, total, lane):
    """Indices, eased progress, lateral arc and visibility for one persistent lane."""
    stride = lanes(total)
    if lane >= total or progress < lane:
        return None
    start = lane + int((progress - lane) // stride) * stride
    start = min(start, lane + ((total - 1 - lane) // stride) * stride)
    end = min(start + stride, total - 1)
    if end - start < stride:
        end = start
    phase = (progress - start) / stride
    rest = 0.14 + 0.035 * (lane % 5)
    u = max(0, min(1, (phase - rest) / (0.98 - rest)))
    u = u * u * (3 - 2 * u)
    arc = sin(pi * u) * (0.075 + 0.02 * (lane % 4)) * (-1 if lane % 2 else 1)
    return start, end, u, arc, min(1, (progress - lane + 1) * 0.48)


def world_point(job, point):
    """PDF coordinates increase down the sheet. Keep the source untouched."""
    x, y, z = point
    return (x, -y if job.get("paper_y_down") else y, z)


def sun_direction(job):
    # Incoming light from the entrance side, independent of the camera.
    return world_point(job, (0.58, 1, -0.92))


def set_sky(scene, sun, night=False):
    sky = scene.world.node_tree.nodes["Background"]
    sky.inputs[0].default_value = (0.56, 0.73, 1, 1) if night else (0.76, 0.86, 1, 1)
    sky.inputs[1].default_value = 0.065 if night else 0.88
    sun.energy = 0.04 if night else 2.25


def daylight(scene, job):
    import bpy
    from mathutils import Vector

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    sun = bpy.data.lights.new("Daylight", "SUN")
    set_sky(scene, sun)
    sun.color = (1, 0.91, 0.79)
    sun.angle = 0.19
    obj = bpy.data.objects.new("Daylight", sun)
    scene.collection.objects.link(obj)
    obj.rotation_euler = Vector(sun_direction(job)).to_track_quat("-Z", "Y").to_euler()
    return sun


def surface_key(job, kind, mat):
    if job.get("domain") == "landscape" and kind == "box_slab" and mat == "green":
        return "lawn"
    return mat


def grass(mat, point, mask=None):
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = 0.87

    def noise(vector, scale, detail):
        tex = nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = scale
        tex.inputs["Detail"].default_value = detail
        links.new(vector, tex.inputs[0])
        return tex.outputs["Fac"]

    # World units keep turf detail independent of the site mesh dimensions.
    patches = nodes.new("ShaderNodeMixRGB")
    patches.inputs[0].default_value = 0.66
    links.new(noise(point, 0.64, 3), patches.inputs[1])
    links.new(noise(point, 6.5, 3), patches.inputs[2])
    stretch = nodes.new("ShaderNodeVectorMath")
    stretch.operation = "MULTIPLY"
    stretch.inputs[1].default_value = (1, 0.32, 1)
    links.new(point, stretch.inputs[0])
    blades = noise(stretch.outputs[0], 105, 2)
    variation = nodes.new("ShaderNodeMixRGB")
    variation.inputs[0].default_value = 0.44
    links.new(patches.outputs[0], variation.inputs[1])
    links.new(blades, variation.inputs[2])
    tones = nodes.new("ShaderNodeValToRGB")
    links.new(variation.outputs[0], tones.inputs[0])
    dark, light = tones.color_ramp.elements
    dark.position, dark.color = 0.32, (0.042, 0.088, 0.028, 1)
    light.position, light.color = 0.68, (0.234, 0.319, 0.084, 1)
    tones.color_ramp.elements.new(0.5).color = (0.103, 0.182, 0.047, 1)
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 0.005
    bump.inputs["Strength"].default_value = 0.32
    links.new(blades, bump.inputs["Height"])
    links.new(bump.outputs[0], shader.inputs["Normal"])
    if mask is None:
        links.new(tones.outputs[0], shader.inputs["Base Color"])
        return
    strength = nodes.new("ShaderNodeMath")
    strength.operation = "MULTIPLY"
    strength.inputs[1].default_value = 0.32
    links.new(mask, strength.inputs[0])
    links.new(strength.outputs[0], bump.inputs["Strength"])
    mix = nodes.new("ShaderNodeMixRGB")
    links.new(mask, mix.inputs[0])
    stone = nodes.new("ShaderNodeMixRGB")
    stone.inputs[1].default_value = (0.28, 0.26, 0.22, 1)
    stone.inputs[2].default_value = (0.40, 0.38, 0.34, 1)
    links.new(noise(point, 14, 2), stone.inputs[0])
    links.new(stone.outputs[0], mix.inputs[1])
    links.new(tones.outputs[0], mix.inputs[2])
    return mix.outputs[0]


def site_surface(mat, job, parts):
    # Shade only the existing site. Keep plan geometry and exported IDs intact.
    slabs = [p for p in parts if p[1] == "slab"]
    if not slabs or job.get("domain"):
        return
    w, d = (max(p[i] for p in slabs) / 1000 for i in (6, 7))
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    point = nodes.new("ShaderNodeNewGeometry").outputs["Position"]
    center = nodes.new("ShaderNodeVectorMath")
    center.operation = "SUBTRACT"
    links.new(point, center.inputs[0])
    center.inputs[1].default_value = world_point(job, (w / 2, d / 2, 0))
    dist = nodes.new("ShaderNodeVectorMath")
    dist.operation = "ABSOLUTE"
    links.new(center.outputs[0], dist.inputs[0])
    outside = nodes.new("ShaderNodeVectorMath")
    outside.operation = "SUBTRACT"
    links.new(dist.outputs[0], outside.inputs[0])
    outside.inputs[1].default_value = (w / 2, d / 2, 0)
    xy = nodes.new("ShaderNodeSeparateXYZ")
    links.new(outside.outputs[0], xy.inputs[0])
    edge = nodes.new("ShaderNodeMath")
    edge.operation = "MAXIMUM"
    for i in (0, 1):
        links.new(xy.outputs[i], edge.inputs[i])
    border = nodes.new("ShaderNodeMapRange")
    border.inputs["From Min"].default_value = 0.94
    border.inputs["From Max"].default_value = 0.96
    links.new(edge.outputs[0], border.inputs[0])
    surface_color = grass(mat, point, border.outputs[0])
    # Desaturate distant grass into a cool horizon without fogging the facade.
    haze = nodes.new("ShaderNodeMapRange")
    haze.interpolation_type = "SMOOTHSTEP"
    haze.inputs["From Min"].default_value = 6
    haze.inputs["From Max"].default_value = 32
    links.new(edge.outputs[0], haze.inputs[0])
    fade = nodes.new("ShaderNodeMixRGB")
    links.new(haze.outputs[0], fade.inputs[0])
    links.new(surface_color, fade.inputs[1])
    fade.inputs[2].default_value = (0.45, 0.53, 0.64, 1)
    shader = nodes["Principled BSDF"]
    links.new(fade.outputs[0], shader.inputs["Base Color"])


def material_preview(space):
    space.shading.type = "MATERIAL"
    space.shading.use_scene_lights = True
    space.shading.use_scene_world = True


def cycles_defaults(scene):
    import sys
    import bpy

    scene.render.engine = "CYCLES"
    settings = scene.cycles
    settings.max_bounces = 8
    settings.samples = 256
    settings.use_adaptive_sampling = True
    settings.adaptive_threshold = 0.01
    settings.use_denoising = True
    settings.preview_samples = 64
    settings.use_preview_denoising = True
    settings.preview_denoising_start_sample = 4
    if sys.platform == "darwin":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        if any(t[0] == "METAL" for t in prefs.get_device_types(bpy.context)):
            devices = prefs.get_devices_for_type("METAL")
            if any(d.type == "METAL" for d in devices):
                prefs.compute_device_type = "METAL"
                for device in devices:
                    device.use = device.type == "METAL"
                settings.device = "GPU"
