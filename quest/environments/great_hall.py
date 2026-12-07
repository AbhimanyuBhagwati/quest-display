"""A castle's great hall at night, with floating candles under an enchanted sky.

An original hall: grey stone walls eleven metres high with tall leaded lancet windows, pilasters carrying iron
torches and long burgundy banners (a plain gold star, no heraldry), four long oak tables laid with gold plates
and goblets, a dais with a high table under a great traceried window. The hall has no roof you can see: above
the walls is the night sky, with drifting cloud, the Milky Way and the moon, and some four hundred and fifty
candles float in the air between it and the tables. The moon shines in through the windows and lays their
lattices across the flagstones.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import common  # noqa: E402

r = math.radians
rng = random.Random(5)
scene = common.reset()

FLOOR = -common.EYE_TO_FLOOR
HALF_W = 8.0                 # side walls at x = ±8
BACK, END = -14.0, 22.0      # back wall (doors) and end wall (window, dais)
WALL_TOP = FLOOR + 11.0
END_TOP = FLOOR + 13.5
THICK = 1.0
WINDOW_Y = (-10.0, -5.5, -1.0, 3.5, 8.0, 12.5)
WINDOW_W, SILL, SPRING, RISE = 2.0, FLOOR + 3.2, FLOOR + 8.4, 1.7
DAIS_Y, DAIS_H = 17.0, 0.45
CANDLE = (1.0, 0.55, 0.24)
FIRE = (1.0, 0.42, 0.14)


def aim(direction):
    return Vector(direction).to_track_quat("-Z", "Y").to_euler()


# ---------------------------------------------------------------------------------------------------------
# Materials

stone = common.pbr("stone", "medieval_blocks_03", scale=3.2, tint=(0.62, 0.6, 0.58), normal_strength=1.0,
                   bump=0.6)
rough_stone = common.pbr("rough stone", "castle_wall_varriation", scale=1.6, tint=(0.6, 0.58, 0.56),
                         normal_strength=0.9)
flagstones = common.pbr("flagstones", "monastery_stone_floor", scale=3.0, tint=(0.62, 0.58, 0.54),
                        roughness_scale=0.8, normal_strength=0.8, bump=0.4)
oak = common.pbr("oak", "dark_wood", scale=1.6, tint=(0.5, 0.4, 0.34), roughness_scale=0.8, normal_strength=0.5)
oak.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = 0.25
gold = common.metal("gold", (0.92, 0.7, 0.35), 0.22)
old_gold = common.metal("old gold", (0.7, 0.52, 0.26), 0.32)
iron = common.material("iron", (0.03, 0.03, 0.032), 0.5, metallic=0.75)
wax = common.material("wax", (0.74, 0.66, 0.52), 0.4, Subsurface_Weight=0.8, Subsurface_Scale=0.02)
glow = common.glow_material("candle glow", (1.0, 0.55, 0.22), 1.1, falloff=7.0)
flame = common.flame_material("flame", 20.0)
torch_flame = common.flame_material("torch flame", 22.0)
for m in (flame, torch_flame):
    m.cycles.emission_sampling = "NONE"   # their point lights do the lighting; don't sample a mesh per flame too
runner = common.pbr("runner", "velour_velvet", scale=0.5, tint=(0.32, 0.05, 0.05), normal_strength=0.4)


def banner_material():
    """Burgundy velvet with a gold border and a gold eight-pointed star, on UV 0…1."""
    m = common.pbr("banner", "velour_velvet", scale=0.5, tint=(0.2, 0.022, 0.03), normal_strength=0.6)
    tree = m.node_tree
    sh = common.Shader(tree)
    bsdf = tree.nodes["Principled BSDF"]
    cloth = bsdf.inputs["Base Color"].links[0].from_socket
    uv = sh.node("ShaderNodeUVMap", uv_map="UVMap").outputs["UV"]
    u, v, _ = sh.xyz(uv)
    du = sh.math("MINIMUM", u, sh.sub(1.0, u))
    dv = sh.math("MINIMUM", v, sh.sub(1.0, v))
    border = sh.math("LESS_THAN", sh.math("MINIMUM", sh.mul(du, 1.3), sh.mul(dv, 4.5)), 0.06)
    inner = sh.mul(sh.math("LESS_THAN", sh.math("MINIMUM", sh.mul(du, 1.3), sh.mul(dv, 4.5)), 0.085),
                   sh.math("GREATER_THAN", sh.math("MINIMUM", sh.mul(du, 1.3), sh.mul(dv, 4.5)), 0.075))
    x = sh.mul(sh.sub(u, 0.5), 1.3)
    y = sh.mul(sh.sub(v, 0.62), 4.5)
    radius = sh.math("SQRT", sh.add(sh.mul(x, x), sh.mul(y, y)))
    angle = sh.math("ARCTAN2", y, x)
    spikes = sh.add(0.09, sh.mul(sh.math("POWER", sh.math("ABSOLUTE", sh.math("COSINE", sh.mul(angle, 4.0))),
                                         8.0), 0.17))
    star = sh.math("LESS_THAN", radius, spikes)
    ring = sh.mul(sh.math("GREATER_THAN", radius, 0.33), sh.math("LESS_THAN", radius, 0.345))
    gilt = sh.math("MAXIMUM", sh.math("MAXIMUM", border, inner), sh.math("MAXIMUM", star, ring))
    colour = sh.mix(gilt, cloth, (0.75, 0.52, 0.2))
    sh.set(bsdf.inputs["Base Color"], colour)
    sh.set(bsdf.inputs["Metallic"], sh.mul(gilt, 0.85))
    sh.set(bsdf.inputs["Roughness"], sh.add(0.75, sh.mul(gilt, -0.4)))
    bsdf.inputs["Sheen Weight"].default_value = 0.7
    bsdf.inputs["Sheen Roughness"].default_value = 0.4
    return m


def leaded_glass():
    """Clear old glass in a diamond lattice of lead cames: the sky shows through, and moonlight casts the
    lattice on the floor."""
    m = bpy.data.materials.new("leaded glass")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    position = sh.node("ShaderNodeTexCoord").outputs["Object"]
    _, a, b = sh.xyz(position)
    s = sh.div(sh.add(a, b), 0.2)
    t = sh.div(sh.sub(a, b), 0.2)

    def came(value):
        return sh.math("GREATER_THAN", sh.math("ABSOLUTE", sh.sub(sh.math("FRACT", value), 0.5)), 0.46)

    lead = sh.math("MAXIMUM", came(s), came(t))
    tint = sh.mix(sh.noise(position, 3.0, 2.0), (0.82, 0.88, 0.86), (0.9, 0.92, 0.84))
    glass = sh.node("ShaderNodeBsdfTransparent", {"Color": tint})
    glossy = sh.node("ShaderNodeBsdfGlossy", {"Color": (1, 1, 1), "Roughness": 0.08})
    sheen = sh.node("ShaderNodeMixShader", {"Fac": 0.06})
    sh.set(sheen.inputs[1], glass.outputs[0])
    sh.set(sheen.inputs[2], glossy.outputs[0])
    metal = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": (0.03, 0.03, 0.03), "Metallic": 0.6,
                                                 "Roughness": 0.5})
    mix = sh.node("ShaderNodeMixShader", {"Fac": lead})
    sh.set(mix.inputs[1], sheen.outputs[0])
    sh.set(mix.inputs[2], metal.outputs[0])
    sh.output(mix.outputs[0])
    return m


banner_mat = banner_material()
glass = leaded_glass()

# ---------------------------------------------------------------------------------------------------------
# Shell: floor, walls with window and door openings cut out, pilasters, corbel table

length = END - BACK
mid_y = (BACK + END) / 2
common.box("floor", (0, mid_y, FLOOR - 0.1), (2 * HALF_W + 2 * THICK, length + 2 * THICK, 0.2), flagstones)

cutters = bpy.data.collections.new("cutters")
scene.collection.children.link(cutters)
cutters.hide_render = True


def cutter(name, profile, location, rotation, thickness=THICK * 3):
    mesh = common.prism(name, profile, thickness)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = rotation
    cutters.objects.link(obj)
    obj.hide_render = True
    return obj


walls = []
for side in (-1, 1):
    wall = common.box(f"wall {side}", (side * (HALF_W + THICK / 2), mid_y, (FLOOR + WALL_TOP) / 2),
                      (THICK, length + 2 * THICK, WALL_TOP - FLOOR), stone)
    walls.append(wall)
end_wall = common.box("end wall", (0, END + THICK / 2, (FLOOR + END_TOP) / 2), (2 * HALF_W + 2 * THICK, THICK,
                                                                               END_TOP - FLOOR), stone)
back_wall = common.box("back wall", (0, BACK - THICK / 2, (FLOOR + WALL_TOP) / 2), (2 * HALF_W + 2 * THICK, THICK,
                                                                                   WALL_TOP - FLOOR), stone)
walls += [end_wall, back_wall]

side_window = common.pointed_arch(WINDOW_W, 0.0, SPRING - SILL, RISE)
for side in (-1, 1):
    for y in WINDOW_Y:
        cutter(f"window cut {side} {y}", side_window, (side * (HALF_W + THICK / 2), y, SILL), (0, 0, 0))
END_W, END_SILL, END_SPRING, END_RISE = 6.0, FLOOR + 2.4, FLOOR + 8.5, 4.0
end_window = common.pointed_arch(END_W, 0.0, END_SPRING - END_SILL, END_RISE, 24)
cutter("end window cut", end_window, (0, END + THICK / 2, END_SILL), (0, 0, r(90)))
door = common.pointed_arch(3.2, 0.0, 3.6, 2.0)
cutter("door cut", door, (0, BACK - THICK / 2, FLOOR - 0.01), (0, 0, r(90)))
for wall in walls:
    mod = wall.modifiers.new("openings", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.operand_type = "COLLECTION"
    mod.collection = cutters
    mod.solver = "EXACT"

# Glass in every window, in the middle of the wall's thickness.
for side in (-1, 1):
    for y in WINDOW_Y:
        pane = common.prism(f"pane {side} {y}", side_window, 0.01, glass)
        common.instance(f"pane {side} {y}", pane, (side * (HALF_W + THICK / 2), y, SILL))
        mullion = common.box(f"mullion {side} {y}", (side * (HALF_W + THICK / 2), y, (SILL + SPRING) / 2),
                             (0.22, 0.14, SPRING - SILL), rough_stone, bevel=0.02)
        common.box(f"transom {side} {y}", (side * (HALF_W + THICK / 2), y, SILL + 2.6), (0.22, WINDOW_W, 0.12),
                   rough_stone, bevel=0.02)
        common.box(f"sill {side} {y}", (side * (HALF_W + 0.2), y, SILL - 0.05), (0.5, WINDOW_W + 0.3, 0.12),
                   rough_stone, bevel=0.02)
end_pane = common.prism("end pane", end_window, 0.01, glass)
common.instance("end pane", end_pane, (0, END + THICK / 2, END_SILL), (0, 0, r(90)))
# Four mullions up to the spring of the arch, three transoms, and in the arch head geometric tracery: a rose
# window (a ring with eight spokes to a hub) between two smaller four-spoked roundels.
for k in range(1, 5):
    x = -END_W / 2 + END_W * k / 5
    common.box(f"end mullion {k}", (x, END + THICK / 2, (END_SILL + END_SPRING) / 2),
               (0.18, 0.26, END_SPRING - END_SILL), rough_stone, bevel=0.02)
for z in (END_SILL + 2.2, END_SILL + 4.4, END_SPRING):
    common.box(f"end transom {z:.1f}", (0, END + THICK / 2, z), (END_W, 0.24, 0.16), rough_stone, bevel=0.02)


def roundel(name, x, z, radius, spokes):
    face = (x, END + THICK / 2, z)
    ring = common.cylinder(name, face, radius, 0.24, rough_stone, 64, (r(90), 0, 0))
    hole = common.cylinder(name + " hole", face, radius - 0.13, 0.3, None, 64, (r(90), 0, 0))
    hole.hide_render = True
    cut = ring.modifiers.new("hole", "BOOLEAN")
    cut.operation = "DIFFERENCE"
    cut.object = hole
    cut.solver = "EXACT"
    common.cylinder(name + " hub", face, radius * 0.16, 0.26, rough_stone, 32, (r(90), 0, 0))
    for i in range(spokes // 2):  # each bar is two spokes, across the whole ring
        # Built at the origin (box() bakes its position into the mesh), then turned about the roundel's centre.
        bar = common.box(f"{name} spoke {i}", (0, 0, 0), (2 * radius - 0.12, 0.2, 0.08), rough_stone, bevel=0.015)
        bar.location = face
        bar.rotation_euler = (0, math.pi * i * 2 / spokes, 0)


roundel("rose window", 0.0, END_SPRING + 1.75, 1.25, 8)
for side in (-1, 1):
    roundel(f"roundel {side}", side * 1.75, END_SPRING + 0.75, 0.55, 4)

# Pilasters between the windows, carrying a corbel table along the wall top.
PIERS = [(-12.25), (-7.75), (-3.25), (1.25), (5.75), (10.25), (14.75)]
for side in (-1, 1):
    for y in PIERS:
        x = side * (HALF_W - 0.17)
        common.box(f"pilaster {side} {y}", (x, y, (FLOOR + WALL_TOP) / 2), (0.36, 0.7, WALL_TOP - FLOOR), stone,
                   bevel=0.03)
        common.box(f"pilaster base {side} {y}", (side * (HALF_W - 0.22), y, FLOOR + 0.3), (0.46, 0.84, 0.6),
                   rough_stone, bevel=0.03)
        common.box(f"pilaster cap {side} {y}", (side * (HALF_W - 0.25), y, WALL_TOP - 1.2), (0.52, 0.9, 0.3),
                   rough_stone, bevel=0.03)
    common.box(f"cornice {side}", (side * (HALF_W - 0.2), mid_y, WALL_TOP - 0.25), (0.4, length, 0.5),
               rough_stone, bevel=0.03)
    for k in range(int(length / 0.9)):
        y = BACK + 0.45 + k * 0.9
        common.box(f"corbel {side} {k}", (side * (HALF_W - 0.25), y, WALL_TOP - 0.62), (0.32, 0.22, 0.26),
                   rough_stone, bevel=0.03)
common.box("cornice back", (0, BACK + 0.2, WALL_TOP - 0.25), (2 * HALF_W, 0.4, 0.5), rough_stone, bevel=0.03)
# The end wall's stops either side of the great window, whose head rises through it.
stop = 2.7
for side in (-1, 1):
    common.box(f"cornice end {side}", (side * (stop + HALF_W) / 2, END - 0.2, WALL_TOP - 0.25),
               (HALF_W - stop, 0.4, 0.5), rough_stone, bevel=0.03)

# Doors at the back: oak planks with iron straps, under the arch.
for side in (-1, 1):
    leaf = common.box(f"door {side}", (side * 0.8, BACK - 0.3, FLOOR + 2.3), (1.58, 0.12, 4.6), oak, bevel=0.01)
    for z in (FLOOR + 0.6, FLOOR + 2.0, FLOOR + 3.4):
        common.box(f"strap {side} {z:.1f}", (side * 0.85, BACK - 0.23, z), (1.4, 0.02, 0.09), iron, bevel=0.005)

# ---------------------------------------------------------------------------------------------------------
# Dais and high table

common.box("dais", (0, (DAIS_Y + END) / 2, FLOOR + DAIS_H / 2), (2 * HALF_W, END - DAIS_Y, DAIS_H), rough_stone,
           bevel=0.02)
for k in range(3):
    common.box(f"dais step {k}", (0, DAIS_Y - 0.3 - k * 0.3, FLOOR + DAIS_H * (2 - k) / 3 - DAIS_H / 6),
               (6.0, 0.3, DAIS_H * (3 - k) / 3), rough_stone, bevel=0.02)
high = (0.0, DAIS_Y + 2.2, FLOOR + DAIS_H)
common.box("high table", (high[0], high[1], high[2] + 0.76), (9.0, 1.1, 0.07), oak, bevel=0.01)
common.box("high table cloth", (high[0], high[1] - 0.5, high[2] + 0.45), (9.04, 0.04, 0.6), runner, bevel=0.01)
for k in range(9):
    x = -4.0 + k
    back_h = 2.2 if k == 4 else 1.5
    common.box(f"chair seat {k}", (x, high[1] + 0.85, high[2] + 0.48), (0.6, 0.55, 0.08), oak, bevel=0.01)
    common.box(f"chair back {k}", (x, high[1] + 1.1, high[2] + 0.48 + back_h / 2), (0.62 if k != 4 else 0.8, 0.08,
                                                                                    back_h), oak, bevel=0.01)

# ---------------------------------------------------------------------------------------------------------
# Long tables, benches, place settings

TABLE_X = (-6.1, -3.0, 3.0, 6.1)
T0, T1 = -11.0, 15.0
plate = common.lathe_mesh("plate", [(0.0, 0.0), (0.09, 0.0), (0.11, 0.008), (0.135, 0.018), (0.13, 0.02),
                                    (0.1, 0.012), (0.0, 0.01)], 32)
goblet = common.lathe_mesh("goblet", [(0.0, 0.0), (0.04, 0.0), (0.04, 0.006), (0.008, 0.02), (0.006, 0.09),
                                      (0.012, 0.1), (0.036, 0.12), (0.042, 0.17), (0.04, 0.17), (0.034, 0.125),
                                      (0.0, 0.11)], 24)
pitcher = common.lathe_mesh("pitcher", [(0.0, 0.0), (0.06, 0.0), (0.075, 0.06), (0.07, 0.14), (0.045, 0.2),
                                        (0.05, 0.25), (0.045, 0.25), (0.0, 0.2)], 24)
for x in TABLE_X:
    top = FLOOR + 0.78
    common.box(f"table {x}", (x, (T0 + T1) / 2, top - 0.04), (1.05, T1 - T0, 0.08), oak, bevel=0.012)
    common.box(f"runner {x}", (x, (T0 + T1) / 2, top + 0.002), (0.34, T1 - T0 - 0.4, 0.004), runner)
    for y in [T0 + 0.5 + k * 2.6 for k in range(11)]:
        common.box(f"trestle {x} {y:.1f}", (x, y, FLOOR + 0.37), (0.8, 0.12, 0.74), oak, bevel=0.01)
    for bx in (x - 0.78, x + 0.78):
        common.box(f"bench {bx}", (bx, (T0 + T1) / 2, FLOOR + 0.43), (0.34, T1 - T0, 0.06), oak, bevel=0.01)
        for y in [T0 + 0.6 + k * 3.25 for k in range(9)]:
            common.box(f"bench leg {bx} {y:.1f}", (bx, y, FLOOR + 0.2), (0.28, 0.08, 0.4), oak, bevel=0.008)
    for y in [T0 + 0.5 + k * 0.62 for k in range(int((T1 - T0 - 1.0) / 0.62) + 1)]:
        for side in (-1, 1):
            common.instance(f"plate {x} {y:.2f} {side}", plate, (x + side * 0.33, y + rng.uniform(-0.03, 0.03), top),
                            (0, 0, 0), material_=gold)
            common.instance(f"goblet {x} {y:.2f} {side}", goblet,
                            (x + side * 0.2, y + 0.2 + rng.uniform(-0.03, 0.03), top), material_=gold)
    for y in [T0 + 2.0 + k * 4.0 for k in range(7)]:
        common.instance(f"pitcher {x} {y:.1f}", pitcher, (x + rng.uniform(-0.05, 0.05), y, top), material_=old_gold)

# ---------------------------------------------------------------------------------------------------------
# Banners and torches on the pilasters

for side in (-1, 1):
    for k, y in enumerate(PIERS[1:-1]):
        width, top, bottom = 1.25, WALL_TOP - 1.5, WALL_TOP - 6.3
        x = side * (HALF_W - 0.42)
        verts, faces, uvs = [], [], []
        cols, rows = 24, 2
        for i in range(cols + 1):
            t = i / cols
            fold = 0.035 * math.sin(t * math.pi * 7 + k) + 0.02 * math.sin(t * math.pi * 3.1)
            for j in range(rows + 1):
                s = j / rows
                z = bottom + (top - bottom) * s
                tail = (1 - s) ** 3 * 0.12 * (1 - abs(2 * t - 1))   # the swallow-tail point at the bottom
                verts.append((x - side * fold, y - width / 2 + width * t, z - tail))
                uvs.append((t, s))
        for i in range(cols):
            for j in range(rows):
                a = i * (rows + 1) + j
                faces.append((a, a + rows + 1, a + rows + 2, a + 1))
        mesh = bpy.data.meshes.new(f"banner {side} {k}")
        mesh.from_pydata(verts, [], faces)
        layer = mesh.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", [c for f in faces for i in f for c in uvs[i]])
        mesh.update()
        mesh.shade_smooth()
        banner = bpy.data.objects.new(f"banner {side} {k}", mesh)
        scene.collection.objects.link(banner)
        banner.data.materials.append(banner_mat)
        banner.modifiers.new("thickness", "SOLIDIFY").thickness = 0.01
        common.cylinder(f"banner pole {side} {k}", (x, y, top + 0.04), 0.022, width + 0.3, iron, 16,
                        (r(90), 0, 0))
        for e in (-1, 1):
            common.sphere(f"finial {side} {k} {e}", (x, y + e * (width / 2 + 0.17), top + 0.04), 0.04, gold, 16)

bracket = common.lathe_mesh("torch cup", [(0.0, 0.0), (0.03, 0.0), (0.09, 0.14), (0.1, 0.18), (0.08, 0.18),
                                          (0.0, 0.06)], 20)
torch_flame_mesh = common.flame_mesh("torch flame mesh", 1.0, 0.25)
for side in (-1, 1):
    for y in PIERS:
        x = side * (HALF_W - 0.62)
        z = FLOOR + 2.7
        common.instance(f"torch {side} {y}", bracket, (x, y, z), material_=iron)
        arm = common.cylinder(f"torch arm {side} {y}", (side * (HALF_W - 0.45), y, z - 0.12), 0.02, 0.42, iron,
                              12, (0, side * r(60), 0))
        for i in range(3):
            h = rng.uniform(0.28, 0.42)
            common.instance(f"torch flame {side} {y} {i}", torch_flame_mesh,
                            (x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.03, 0.03), z + 0.15),
                            (rng.uniform(-0.1, 0.1), rng.uniform(-0.1, 0.1), 0), (h * 0.4, h * 0.4, h),
                            torch_flame)
        common.point_light(f"torch light {side} {y}", (x, y, z + 0.35), 70.0, FIRE, 0.08)

# ---------------------------------------------------------------------------------------------------------
# Floating candles

candle_meshes = [common.lathe_mesh(f"candle {k}", [(0.0, 0.0), (0.019 + 0.003 * k, 0.0)] + [
    (0.019 + 0.003 * k + 0.002 * math.sin(i * 1.7 + k), h) for i, h in enumerate(
        [0.03, 0.07, 0.11, 0.15, 0.17 + 0.04 * k])] + [(0.016, 0.175 + 0.04 * k), (0.0, 0.17 + 0.04 * k)], 16)
    for k in range(3)]
flame_mesh = common.flame_mesh("candle flame", 0.04, 0.008)
glow_mesh = bpy.data.meshes.new("glow sphere")
common.sphere("glow template", (0, 0, 0), 0.045, None, 16)
glow_mesh = bpy.context.object.data
bpy.data.objects.remove(bpy.context.object)
count = 0
grid = 0.95
y = BACK + 1.2
while y < DAIS_Y + 3.5:
    x = -HALF_W + 0.9
    while x < HALF_W - 0.9:
        px, py = x + rng.uniform(-0.4, 0.4), y + rng.uniform(-0.4, 0.4)
        pz = rng.uniform(FLOOR + 4.2, FLOOR + 9.6)
        near = math.hypot(px, py) < 2.6 and pz < FLOOR + 5.5
        if not near and rng.random() < 0.82:
            k = rng.randrange(3)
            height = 0.175 + 0.04 * k
            tilt = (rng.uniform(-0.04, 0.04), rng.uniform(-0.04, 0.04), rng.uniform(0, math.pi))
            common.instance(f"candle {count}", candle_meshes[k], (px, py, pz), tilt, material_=wax)
            common.instance(f"candle flame {count}", flame_mesh, (px, py, pz + height + 0.008), (0, 0, 0),
                            material_=flame)
            common.point_light(f"candle light {count}", (px, py, pz + height + 0.025), 1.6, CANDLE, 0.01)
            common.camera_only(common.instance(f"candle glow {count}", glow_mesh, (px, py, pz + height + 0.026),
                                               material_=glow))
            count += 1
        x += grid
    y += grid
print(f"{count} floating candles")

# ---------------------------------------------------------------------------------------------------------
# The sky that is the ceiling, and the moon through the windows

moon_dir = Vector((0.28, 0.9, 0.34)).normalized()
common.night_sky(scene, 1.0, milky_way=(0.6, -0.2, 0.77), clouds=0.55, moon=tuple(moon_dir), star_brightness=0.5)
common.sun_light("moonlight", aim(-moon_dir), 0.35, (0.62, 0.72, 1.0), 0.55)
# Soft cool fill from the open sky above (the world alone is too faint to read the stone by).
common.area_light("sky fill", (0, mid_y, WALL_TOP + 3.0), (0, 0, 0), (2 * HALF_W, length), 900.0,
                  (0.45, 0.55, 0.9))

common.render(scene, "great_hall", samples=512, exposure=1.0, look="AgX - Base Contrast")
