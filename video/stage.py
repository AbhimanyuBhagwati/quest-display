"""Blender helpers for the showcase: a room from quest/environments, dressed for film.

`load_room` runs a room's own scene script with `common.render` replaced by a stand-in that only remembers how
the room asked to be rendered (exposure, look). Then: the floating screens (`screens`), flames that flicker
(`flicker`), a camera that follows a smooth path (`camera_path`) and the render settings for the frames
(`film`).
"""
import math
import os
import runpy
import sys
import time
import zlib

import bpy
import numpy as np
from mathutils import Vector, kdtree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import shots  # noqa: E402

sys.path.insert(0, shots.ENVIRONMENTS)
import common  # noqa: E402

DESKTOPS = os.path.join(shots.BUILD, "desktop")
SCREEN_W, SCREEN_ASPECT = 1.2, 16 / 10          # theater.cpp: a new screen is 1.2 m wide, 16:10
SCREEN_DISTANCE, SCREEN_LIFT = 1.5, 0.08         # 1.5 m away, a little above the eyes
SCREEN_GAP = math.radians(3.0)                   # between screens side by side
BAR_W, BAR_H, BAR_GAP = 0.24, 0.024, 0.045       # the move bar under each screen


def argv():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def flag(name, default=None, kind=str):
    a = argv()
    if name in a:
        return kind(a[a.index(name) + 1])
    return default


# ---------------------------------------------------------------------------------------------------------
# The room


def load_room(name):
    """Builds quest/environments/<name>.py in this Blender, without its 360° render. Returns the scene and the
    arguments the room passed to common.render (exposure, look, ...)."""
    asked = {}

    def remember(scene, room, **kwargs):
        asked.update(kwargs, name=room)

    common.render = remember
    saved = sys.argv
    sys.argv = [saved[0]]           # the room sees no flags (the Cinema reads --stars, --screen-light)
    try:
        runpy.run_path(os.path.join(shots.ENVIRONMENTS, name + ".py"), run_name="__main__")
    finally:
        sys.argv = saved
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    return scene, asked


# ---------------------------------------------------------------------------------------------------------
# Animation helpers (Blender 5 keeps F-curves in an action's layers)


def fcurve(owner, path, index=-1, frame=1):
    """Keys `owner.path[index]` at `frame` with its current value and returns that F-curve."""
    owner.keyframe_insert(path, index=index, frame=frame)
    anim = owner.id_data.animation_data if hasattr(owner, "id_data") else owner.animation_data
    action = anim.action
    bag = action.layers[0].strips[0].channelbag(anim.action_slot)
    if hasattr(owner, "path_from_id") and owner != owner.id_data:
        path = owner.path_from_id(path)
    for fc in bag.fcurves:
        if fc.data_path == path and (index < 0 or fc.array_index == index):
            return fc
    raise KeyError(path)


def noise(owner, path, index, strength, period, phase, depth=1):
    """Smooth random wobble of `owner.path[index]` about its value: ± strength / 2, changing over ~`period`
    frames. Two calls with the same phase and period move together (a flame and its light)."""
    fc = fcurve(owner, path, index)
    mod = fc.modifiers.new("NOISE")
    mod.blend_type = "REPLACE"      # value + (noise − 0.5) × strength
    mod.strength = strength
    mod.scale = period
    mod.phase = phase
    mod.depth = depth
    return mod


def bake(owner, path, values, start=1):
    """Keys every frame of `owner.path` from `values` (a list of floats or vectors), linearly."""
    for i, value in enumerate(values):
        setattr(owner, path, value)
        owner.keyframe_insert(path, frame=start + i)
    anim = owner.id_data.animation_data if hasattr(owner, "id_data") else owner.animation_data
    bag = anim.action.layers[0].strips[0].channelbag(anim.action_slot)
    for fc in bag.fcurves:
        for key in fc.keyframe_points:
            key.interpolation = "LINEAR"


def value_node(tree, name, values, start=1):
    """A Value node in a node tree whose output follows `values` frame by frame (for animating shaders)."""
    node = tree.nodes.new("ShaderNodeValue")
    node.name = node.label = name
    socket = node.outputs[0]
    for i, v in enumerate(values):
        socket.default_value = v
        socket.keyframe_insert("default_value", frame=start + i)
    return socket


# ---------------------------------------------------------------------------------------------------------
# Flames


def _seed(text):
    return (zlib.crc32(text.encode()) % 100000) / 1000.0


def flicker(scene, candle=0.14, fire=0.38, sway=0.07):
    """Makes every flame flicker: its height (and inversely its width), a little sway, and the strength of the
    light beside it, all from the same noise so the light dims as the flame shrinks. Flames with a light
    within 8 cm are candles (calm); the rest (torches, the hearth) are fire (wilder and quicker)."""
    lights = [o for o in scene.objects if o.type == "LIGHT" and o.data.type in ("POINT", "AREA")]
    tree = kdtree.KDTree(len(lights))
    for i, o in enumerate(lights):
        tree.insert(o.matrix_world.translation, i)
    tree.balance()
    groups = {}
    flames = [o for o in scene.objects if o.type == "MESH" and o.active_material is not None
              and "flame" in o.active_material.name]
    glows = [o for o in scene.objects if o.type == "MESH" and o.active_material is not None
             and o.active_material.name.startswith("candle glow")]
    for o in flames:
        position = o.matrix_world.translation
        _, index, distance = tree.find(position)
        calm = distance < 0.08
        key = lights[index].name if distance < 0.6 else o.name
        group = groups.setdefault(key, {"phase": _seed(key), "calm": calm, "light": lights[index]
                                        if distance < 0.6 else None, "flames": []})
        group["flames"].append(o)
    for key, group in groups.items():
        calm, phase = group["calm"], group["phase"]
        amp = candle if calm else fire
        period = 7.0 if calm else 3.5
        for k, o in enumerate(group["flames"]):
            p = phase if calm else phase + 0.37 * k        # the flames of a fire each lick on their own
            sz = o.scale.z
            noise(o, "scale", 2, amp * sz, period, p, 2)
            noise(o, "scale", 0, -0.45 * amp * o.scale.x, period, p, 2)
            noise(o, "scale", 1, -0.45 * amp * o.scale.y, period, p, 2)
            noise(o, "rotation_euler", 0, sway * (1 if calm else 2.5), period * 2.2, p + 11.0, 1)
            noise(o, "rotation_euler", 1, sway * (1 if calm else 2.5), period * 2.2, p + 23.0, 1)
        light = group["light"]
        if light is not None and not light.name.startswith("fire"):
            noise(light.data, "energy", -1, 2.2 * amp * light.data.energy, period, phase, 2)
    # Lights with no flame of their own near them that are flame-coloured (the hearth's glow panel).
    for o in lights:
        if o.name.startswith("fire"):
            data = o.data
            noise(data, "energy", -1, 0.7 * data.energy, 3.5, _seed(o.name), 2)
    for o in glows:   # the halo breathes with its candle
        _, index, distance = tree.find(o.matrix_world.translation)
        if distance < 0.08:
            p = _seed(lights[index].name)
            for axis in range(3):
                noise(o, "scale", axis, 0.6 * candle * o.scale[axis], 7.0, p, 2)
    print(f"flicker: {len(flames)} flames in {len(groups)} groups, {len(glows)} glows")


def moving_fire(scene, frames):
    """The hearth's flames: the noise that shapes them becomes 4D and scrolls upwards, so the tongues rise and
    change shape instead of standing still."""
    for m in bpy.data.materials:
        if not m.name.startswith("fire flame") or not m.use_nodes:
            continue
        tree = m.node_tree
        tex = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeTexNoise")
        tex.noise_dimensions = "4D"
        seconds = [i / shots.FPS for i in range(frames)]
        tree.links.new(value_node(tree, "time", [1.6 * s for s in seconds]), tex.inputs["W"])
        source = tex.inputs["Vector"].links[0].from_socket
        rise = tree.nodes.new("ShaderNodeCombineXYZ")
        tree.links.new(value_node(tree, "rise", [-1.4 * s for s in seconds]), rise.inputs["Z"])
        add = tree.nodes.new("ShaderNodeVectorMath")
        add.operation = "ADD"
        tree.links.new(source, add.inputs[0])
        tree.links.new(rise.outputs[0], add.inputs[1])
        tree.links.new(add.outputs[0], tex.inputs["Vector"])


FIRE_BAR = (0.3, 0.4)   # the hearth fire: how hard it is to be fire at the bottom, and how much harder at the top
FIRE_KELVIN = (1400.0, 2900.0)   # its edges and tips … its heart
FIRE_EDGE = 0.025       # how soft a flame's edge is


def hearth_fire(scene, frames, strength=30.0, coals=True):
    """A real fire for the Library's hearth, in place of its flame cards: a glowing volume whose ragged
    tongues are rising 4D noise, hot and yellow low in the middle and cooling to deep orange at the edges
    and tips, with a bed of coals under the logs. Seen by the camera and in reflections; the room's own fire
    lights still light the room (and flicker)."""
    flames = [o for o in scene.objects if o.type == "MESH" and o.active_material is not None
              and o.active_material.name.startswith("fire flame")]
    if not flames:
        return
    xs = [o.location.x for o in flames]
    ys = [o.location.y for o in flames]
    base = min(o.location.z for o in flames) - 0.04
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    for o in flames:
        bpy.data.objects.remove(o)
    half = (0.09, 0.3)              # m: across the firebox (depth) and along it (the logs' length)
    height = 0.5
    mesh = bpy.data.meshes.new("hearth fire")
    corners = [(x, y, z) for x in (-half[0], half[0]) for y in (-half[1], half[1]) for z in (0.0, height)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(corners, [], faces)
    obj = bpy.data.objects.new("hearth fire", mesh)
    obj.location = (cx - 0.02, cy, base)      # a little back: the fire burns behind the front log
    scene.collection.objects.link(obj)
    for attr in ("visible_diffuse", "visible_transmission", "visible_volume_scatter", "visible_shadow"):
        setattr(obj, attr, False)

    m = bpy.data.materials.new("hearth fire")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    coords = sh.node("ShaderNodeTexCoord")
    gx, gy, gz = sh.xyz(coords.outputs["Generated"])                         # 0…1 across the box
    seconds = [i / shots.FPS for i in range(frames)]
    t = value_node(tree, "time", seconds)
    rising = sh.vec("SUBTRACT", coords.outputs["Object"], sh.combine(0.0, 0.0, sh.mul(t, 0.85)))

    def noise4(scale, w_speed, detail, roughness):
        n = sh.node("ShaderNodeTexNoise", {"Vector": sh.vec("MULTIPLY", rising, scale), "Scale": 1.0,
                                           "W": sh.mul(t, w_speed), "Detail": detail, "Roughness": roughness},
                    noise_dimensions="4D")
        return n.outputs["Fac"]

    big = noise4((9.0, 12.0, 3.0), 0.7, 2.0, 0.5)                             # tongues: tall, a hand wide
    fine = noise4((24.0, 30.0, 11.0), 1.6, 3.0, 0.6)                          # their ragged edges
    # Which tongues are tall just now: a slow wave along the logs.
    tall = sh.node("ShaderNodeTexNoise", {"Vector": sh.combine(0.0, sh.mul(gy, 3.5), 0.0), "Scale": 1.0,
                                          "W": sh.mul(t, 0.45), "Detail": 1.0}, noise_dimensions="4D")
    field = sh.add(sh.add(sh.mul(big, 0.72), sh.mul(fine, 0.28)), sh.mul(sh.sub(tall.outputs["Fac"], 0.5), 0.5))
    across = sh.math("ABSOLUTE", sh.sub(gx, 0.5))
    along = sh.math("ABSOLUTE", sh.sub(gy, 0.5))
    # How hard it is to be fire here: easy low in the middle, harder up high, towards the back and front
    # and towards the ends of the logs.
    bar = sh.add(sh.add(FIRE_BAR[0], sh.mul(sh.math("POWER", gz, 0.9), FIRE_BAR[1])),
                 sh.add(sh.mul(sh.mul(across, across), 1.4), sh.remap(along, 0.33, 0.5, 0.0, 0.45, smooth=True)))
    over = sh.sub(field, bar)
    shown = sh.remap(over, 0.0, FIRE_EDGE, smooth=True)
    heat = sh.mul(sh.remap(over, 0.0, 0.22), sh.sub(1.0, sh.mul(gz, 0.5)))
    colour = sh.blackbody(sh.add(FIRE_KELVIN[0], sh.mul(heat, FIRE_KELVIN[1] - FIRE_KELVIN[0])))
    glow = sh.mul(shown, sh.add(0.15, sh.mul(sh.mul(heat, heat), 2.0)))
    emission = sh.node("ShaderNodeEmission", {"Color": colour, "Strength": sh.mul(glow, strength)})
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(emission.outputs[0], out.inputs["Volume"])
    obj.data.materials.append(m)

    light = scene.objects.get("fire")      # the firelight comes from the flames, not from on the logs
    if light is not None and light.type == "LIGHT":
        light.location.z = base + 0.22
    if coals:
        _coal_bed(scene, (cx, cy, base - 0.075), (2 * half[0] + 0.02, 2 * half[1] + 0.06), frames)
        _charred_logs(scene, frames)
    print(f"hearth fire: {len(flames)} flame cards → a volume at ({cx:.2f}, {cy:.2f}, {base:.2f})")


def _charred_logs(scene, frames):
    """The logs as burning wood: blackened bark split into blocks along the grain, glowing deep orange in
    the splits and underneath (where the coals are), more in some places than others, breathing slowly."""
    logs = [o for o in scene.objects if o.type == "MESH" and o.active_material is not None
            and o.active_material.name.startswith("embers")]
    if not logs:
        return
    m = bpy.data.materials.new("charred log")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    coords = sh.node("ShaderNodeTexCoord")
    p = coords.outputs["Object"]                              # the log's length runs along its local z
    seed = sh.node("ShaderNodeObjectInfo").outputs["Random"]
    p = sh.vec("ADD", p, sh.combine(sh.mul(seed, 13.0), sh.mul(seed, 7.0), sh.mul(seed, 3.0)))
    t = value_node(tree, "time", [i / shots.FPS for i in range(frames)])
    warp = sh.node("ShaderNodeTexNoise", {"Vector": p, "Scale": 14.0, "Detail": 3.0}).outputs["Color"]
    warped = sh.vec("ADD", sh.vec("MULTIPLY", p, (1.0, 1.0, 0.45)), sh.vec("SCALE", warp, scale=0.035))
    blocks = sh.node("ShaderNodeTexVoronoi", {"Vector": warped, "Scale": 24.0, "Randomness": 0.85},
                     feature="DISTANCE_TO_EDGE").outputs["Distance"]
    split = sh.remap(blocks, 0.014, 0.0, smooth=True)                         # 1 in a split
    grain = sh.node("ShaderNodeTexNoise", {"Vector": sh.vec("MULTIPLY", p, (60.0, 60.0, 4.0)), "Scale": 1.0,
                                            "Detail": 6.0, "Roughness": 0.6}).outputs["Fac"]
    normal = sh.node("ShaderNodeNewGeometry").outputs["Normal"]
    _, _, nz = sh.xyz(normal)
    under = sh.remap(nz, 0.2, -0.6)                                           # facing down, into the coals
    patches = sh.node("ShaderNodeTexNoise", {"Vector": p, "Scale": 5.0, "W": sh.mul(t, 0.25), "Detail": 2.0},
                      noise_dimensions="4D").outputs["Fac"]
    alive = sh.add(sh.mul(under, 0.7), sh.mul(sh.remap(patches, 0.62, 0.8), 0.8))
    hot = sh.mul(sh.math("MINIMUM", alive, 1.0), sh.add(sh.mul(split, 0.8), sh.mul(under, 0.12)))
    colour = sh.blackbody(sh.add(950.0, sh.mul(hot, 450.0)))
    emission = sh.node("ShaderNodeEmission", {"Color": colour, "Strength": sh.mul(sh.mul(hot, hot), 4.0)})
    char = sh.mix(sh.remap(grain, 0.35, 0.7), (0.004, 0.0037, 0.0035), (0.018, 0.016, 0.014))
    bump = sh.node("ShaderNodeBump", {"Strength": 0.6, "Distance": 0.004,
                                      "Height": sh.add(sh.mul(split, -1.0), sh.mul(grain, 0.5))})
    wood = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": char, "Roughness": 0.9,
                                                "Specular IOR Level": 0.12, "Normal": bump.outputs[0]})
    add = sh.node("ShaderNodeAddShader")
    sh.set(add.inputs[0], wood.outputs[0])
    sh.set(add.inputs[1], emission.outputs[0])
    sh.output(add.outputs[0])
    for o in logs:
        o.data.materials.clear()
        o.data.materials.append(m)
        o.active_material = m


def _coal_bed(scene, centre, size, frames):
    """Glowing coals and ash on the firebox floor, breathing slowly."""
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=centre)
    bed = bpy.context.object
    bed.name = "coal bed"
    bed.scale = (size[0], size[1], 1.0)
    m = bpy.data.materials.new("coal bed")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    p = sh.node("ShaderNodeTexCoord").outputs["Object"]
    t = value_node(tree, "time", [i / shots.FPS for i in range(frames)])
    cells = sh.node("ShaderNodeTexVoronoi", {"Vector": sh.vec("MULTIPLY", p, (1.0, 2.6, 1.0)), "Scale": 9.0,
                                            "Randomness": 1.0}, voronoi_dimensions="3D")
    lump = sh.remap(cells.outputs["Distance"], 0.42, 0.05, smooth=True)       # each coal: hot in the middle
    breathe = sh.node("ShaderNodeTexNoise", {"Vector": p, "Scale": 3.0, "W": sh.mul(t, 0.35), "Detail": 2.0},
                      noise_dimensions="4D").outputs["Fac"]
    hot = sh.mul(lump, sh.remap(breathe, 0.35, 0.7))
    edge = sh.mul(sh.remap(sh.math("ABSOLUTE", sh.mul(sh.xyz(p)[0], 2.0)), 0.6, 1.0, 1.0, 0.0),
                  sh.remap(sh.math("ABSOLUTE", sh.mul(sh.xyz(p)[1], 2.0)), 0.7, 1.0, 1.0, 0.0))
    hot = sh.mul(hot, edge)
    colour = sh.blackbody(sh.add(950.0, sh.mul(hot, 450.0)))
    emission = sh.node("ShaderNodeEmission", {"Color": colour, "Strength": sh.mul(sh.mul(hot, hot), 6.0)})
    ash = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": (0.03, 0.026, 0.024), "Roughness": 0.95})
    add = sh.node("ShaderNodeAddShader")
    sh.set(add.inputs[0], ash.outputs[0])
    sh.set(add.inputs[1], emission.outputs[0])
    sh.output(add.outputs[0])
    bed.data.materials.append(m)


# ---------------------------------------------------------------------------------------------------------
# Screens


def screen_material(name, image, level, exposure, lights_room=False):
    """A desktop picture as light: `level` is how bright its white shows (1 = display white) at `exposure`."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    tex = sh.node("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image, check_existing=True)
    tex.interpolation = "Cubic"
    tex.extension = "EXTEND"
    front = sh.sub(1.0, sh.node("ShaderNodeNewGeometry").outputs["Backfacing"])
    emission = sh.node("ShaderNodeEmission", {"Color": tex.outputs["Color"],
                                              "Strength": sh.mul(front, level / 2 ** exposure)})
    back = sh.node("ShaderNodeBsdfDiffuse", {"Color": (0.02, 0.02, 0.022)})
    mix = sh.node("ShaderNodeMixShader", {"Fac": front})
    sh.set(mix.inputs[1], back.outputs[0])
    sh.set(mix.inputs[2], emission.outputs[0])
    sh.output(mix.outputs[0])
    m.cycles.emission_sampling = "FRONT" if lights_room else "NONE"
    return m


def bar_material(exposure):
    m = bpy.data.materials.new("move bar")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    emission = sh.node("ShaderNodeEmission", {"Color": (0.85, 0.87, 0.9), "Strength": 0.45 / 2 ** exposure})
    clear = sh.node("ShaderNodeBsdfTransparent")
    mix = sh.node("ShaderNodeMixShader", {"Fac": 0.75})
    sh.set(mix.inputs[1], clear.outputs[0])
    sh.set(mix.inputs[2], emission.outputs[0])
    sh.output(mix.outputs[0])
    m.cycles.emission_sampling = "NONE"
    return m


def _quad(name, width, height, material_):
    w, h = width / 2, height / 2
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-w, 0, -h), (w, 0, -h), (w, 0, h), (-w, 0, h)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    mesh.materials.append(material_)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _pill(name, width, height, material_):
    """A flat rounded bar (the move bar under a screen), facing −Y."""
    r = height / 2
    pts = []
    for cx, a0 in ((width / 2 - r, -math.pi / 2), (-width / 2 + r, math.pi / 2)):   # right end, then left
        for i in range(9):
            a = a0 + math.pi * i / 8
            pts.append((cx + r * math.cos(a), 0, r * math.sin(a)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(pts, [], [tuple(range(len(pts)))])
    mesh.materials.append(material_)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def screens(exposure, head=(0.0, 0.0, 0.0), heading=0.0, pictures=("left", "main", "right"), level=1.0):
    """The theater's screens floating round a seated viewer whose eyes are at `head`, looking along `heading`
    (radians from +Y towards −X): each 1.2 m wide, 1.5 m away, side by side with a 3° gap, as Arrange lays them
    out. They are only seen (no light, no reflections), as on the headset, where they're drawn over the room."""
    bar = bar_material(exposure)
    half = math.atan(SCREEN_W / 2 / SCREEN_DISTANCE)
    count = len(pictures)
    step = 2 * half + SCREEN_GAP
    objects = []
    for i, picture in enumerate(pictures):
        yaw = heading + (count - 1) / 2 * step - i * step       # first picture on the left
        direction = Vector((-math.sin(yaw), math.cos(yaw), 0))
        centre = Vector(head) + direction * SCREEN_DISTANCE + Vector((0, 0, SCREEN_LIFT))
        m = screen_material(f"screen {picture}", os.path.join(DESKTOPS, picture + ".png"), level, exposure)
        height = SCREEN_W / SCREEN_ASPECT
        s = _quad(f"screen {picture}", SCREEN_W, height, m)
        s.location = centre
        s.rotation_euler = (0, 0, yaw)                           # its face (−Y) towards the viewer
        b = _pill(f"bar {picture}", BAR_W, BAR_H, bar)
        b.location = centre - Vector((0, 0, height / 2 + BAR_GAP))
        b.rotation_euler = s.rotation_euler
        for o in (s, b):
            common.camera_only(o)
            o.visible_glossy = False
        objects += [s, b]
    return objects


# ---------------------------------------------------------------------------------------------------------
# Camera


def _catmull(points, t):
    """Centripetal Catmull-Rom through `points` at t in 0…1 (the ends extended straight)."""
    pts = [Vector(p) for p in points]
    if len(pts) == 1:
        return pts[0].copy()
    pts = [2 * pts[0] - pts[1]] + pts + [2 * pts[-1] - pts[-2]]
    segments = len(pts) - 3
    x = min(max(t, 0.0), 1.0) * segments
    i = min(int(x), segments - 1)
    u = x - i
    p0, p1, p2, p3 = pts[i:i + 4]

    def knot(a, b, k):
        return k + max((b - a).length, 1e-5) ** 0.5

    t0 = 0.0
    t1 = knot(p0, p1, t0)
    t2 = knot(p1, p2, t1)
    t3 = knot(p2, p3, t2)
    tt = t1 + (t2 - t1) * u
    a1 = (t1 - tt) / (t1 - t0) * p0 + (tt - t0) / (t1 - t0) * p1
    a2 = (t2 - tt) / (t2 - t1) * p1 + (tt - t1) / (t2 - t1) * p2
    a3 = (t3 - tt) / (t3 - t2) * p2 + (tt - t2) / (t3 - t2) * p3
    b1 = (t2 - tt) / (t2 - t0) * a1 + (tt - t0) / (t2 - t0) * a2
    b2 = (t3 - tt) / (t3 - t1) * a2 + (tt - t1) / (t3 - t1) * a3
    return (t2 - tt) / (t2 - t1) * b1 + (tt - t1) / (t2 - t1) * b2


def ease(t, amount=0.6):
    """Linear blended with smoothstep: `amount` 0 is constant speed, 1 starts and stops at rest."""
    t = min(max(t, 0.0), 1.0)
    return (1 - amount) * t + amount * t * t * (3 - 2 * t)


def camera_path(scene, frames, path, look, lens=28.0, fstop=None, focus=None, ease_amount=0.6, sensor=36.0,
                begin=1, finish=None):
    """A camera that glides through `path` (points) looking at `look` (points, or one point), with the horizon
    level, moving from frame `begin` to `finish` (default: the whole shot) and resting before and after.
    `lens`: focal length in mm (a number, or a list of values to pass through). `focus`: what it's focused on
    (points; default the look point), for depth of field at `fstop`."""
    data = bpy.data.cameras.new("film camera")
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = sensor
    data.clip_start = 0.02
    data.clip_end = 400
    cam = bpy.data.objects.new("film camera", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.frame_start, scene.frame_end = 1, frames
    looks = look if isinstance(look[0], (tuple, list, Vector)) else [look]
    lenses = lens if isinstance(lens, (list, tuple)) else [lens]
    focuses = looks if focus is None else focus if isinstance(focus[0], (tuple, list, Vector)) else [focus]
    locations, rotations, lens_values, focus_values = [], [], [], []
    finish = finish or frames
    for f in range(1, frames + 1):
        t = ease((f - begin) / max(finish - begin, 1), ease_amount)
        p = _catmull(path, t)
        target = _catmull(looks, t)
        d = target - p
        yaw = math.atan2(-d.x, d.y)
        pitch = math.atan2(d.z, math.hypot(d.x, d.y))
        locations.append(p)
        rotations.append((math.pi / 2 + pitch, 0.0, yaw))
        lens_values.append(_catmull([(v, 0, 0) for v in lenses], t).x)
        focus_values.append((_catmull(focuses, t) - p).length)
    bake(cam, "location", locations)
    bake(cam, "rotation_euler", rotations)
    bake(data, "lens", lens_values)
    if fstop:
        data.dof.use_dof = True
        data.dof.aperture_fstop = fstop
        bake(data.dof, "focus_distance", focus_values)
    return cam


# ---------------------------------------------------------------------------------------------------------
# Rendering


def film(scene, asked, samples=512, threshold=0.006, exposure=None, look=None, view=None, min_samples=64):
    """Cycles at the frame size in shots.py, with the room's own look unless told otherwise."""
    common.use_gpu(scene)
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = threshold
    c.adaptive_min_samples = min_samples
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.denoising_prefilter = "ACCURATE"
    c.denoising_quality = "HIGH"
    c.max_bounces = 12
    c.diffuse_bounces = 6
    c.glossy_bounces = 6
    c.transparent_max_bounces = 16
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.blur_glossy = 0.5
    c.use_light_tree = True
    c.seed = 0
    c.use_animated_seed = True       # fresh noise every frame: the denoiser's leftovers don't stick to the lens
    r = scene.render
    r.resolution_x, r.resolution_y = shots.WIDTH, shots.HEIGHT
    r.resolution_percentage = 100
    r.fps = shots.FPS
    r.use_persistent_data = True
    r.use_multiview = False
    view = view or asked.get("view", "AgX")
    scene.view_settings.view_transform = view
    scene.view_settings.look = (look or asked.get("look", "None")) if view == "AgX" else "None"
    scene.view_settings.exposure = asked.get("exposure", 0.0) if exposure is None else exposure
    r.dither_intensity = 1.0
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "16"
    r.image_settings.compression = 15


def render(scene, shot, first=None, last=None, layer=""):
    """Renders frames first…last (default all) into build/frames/<shot>/, skipping any already there, so a
    stopped render picks up where it left off."""
    folder = shots.frames_dir(shot, layer)
    os.makedirs(folder, exist_ok=True)
    scene.render.filepath = os.path.join(folder, "####")
    scene.render.use_overwrite = False
    scene.render.use_placeholder = False
    scene.frame_start = first or 1
    scene.frame_end = last or shots.SHOTS[shot]
    started = time.time()
    bpy.ops.render.render(animation=True)
    count = scene.frame_end - scene.frame_start + 1
    print(f"{shot}{'/' + layer if layer else ''}: frames {scene.frame_start}–{scene.frame_end} "
          f"in {time.time() - started:.0f} s")


def still(scene, frame, path):
    """One frame to `path` (a test still), with its render time."""
    scene.frame_set(frame)
    scene.render.filepath = path
    started = time.time()
    bpy.ops.render.render(write_still=True)
    seconds = time.time() - started
    print(f"STILL {path} frame {frame}: {seconds:.1f} s")
    return seconds
