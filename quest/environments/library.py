"""An old library at night, under a glass lantern open to the stars.

Two storeys of mahogany bookcases (some fourteen thousand books: leather and cloth, matching sets, gilt bands
and title panels) around a gallery with a turned-baluster railing; a marble fireplace with a fire, candlesticks
and an old landscape above it; oxblood Chesterfields; a Persian rug on a herringbone floor; a partner's desk and
a reading table with candelabra; a globe; a rolling ladder. Overhead, a coffered ceiling opens into an
iron-ribbed glass lantern full of stars and the Milky Way, and the moon throws the ribs' shadows across the room.
It is lit by flame: the fire, three-candle brass sconces on the pilasters, and candles on the mantel and tables.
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
rng = random.Random(11)
scene = common.reset()

FLOOR = -common.EYE_TO_FLOOR
X0, X1, Y0, Y1 = -5.5, 5.5, -5.0, 7.0
CASE_DEPTH = 0.4
PILASTER = 0.1
GROUND_TOP = 1.65                      # top of the ground-floor cases
DECK_BOTTOM, DECK_TOP = 1.72, 1.95     # the gallery
DECK_DEPTH = 1.1
UPPER_TOP = 4.45
CEILING = 4.95
LANTERN = (-3.0, 3.0, -2.1, 4.1)       # the opening in the ceiling: x0, x1, y0, y1
SPRING = CEILING + 0.45                # where the lantern's vault starts
RISE = 1.3
FIRE_U = (4.6, 7.4)                    # the chimney breast, along the left wall
# Light colours as a photographer would white-balance them: warm, not orange (raw 2500 K would turn every book
# the same amber).
CANDLE = (1.0, 0.52, 0.22)
FIRE = (1.0, 0.4, 0.12)

# Walls, each with a frame: u along the wall (left to right, facing it), d out from it into the room, z up.
WALLS = {
    "front": ((X0, Y1), (1, 0), (0, -1), X1 - X0),
    "right": ((X1, Y1), (0, -1), (-1, 0), Y1 - Y0),
    "back": ((X1, Y0), (-1, 0), (0, 1), X1 - X0),
    "left": ((X0, Y0), (0, 1), (1, 0), Y1 - Y0),
}


def frame(wall):
    (ox, oy), (ax, ay), (nx, ny), _ = WALLS[wall]

    def to_world(p):
        u, d, z = p
        return (ox + ax * u + nx * d, oy + ay * u + ny * d, z)

    return to_world


def facing(wall):
    """Z rotation that turns local +Y to point out of `wall` into the room."""
    _, _, (nx, ny), _ = WALLS[wall]
    return math.atan2(ny, nx) - math.pi / 2


def aim(direction):
    return Vector(direction).to_track_quat("-Z", "Y").to_euler()


# ---------------------------------------------------------------------------------------------------------
# Materials


def coat(m, weight=0.4, roughness=0.12):
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Coat Weight"].default_value = weight
    bsdf.inputs["Coat Roughness"].default_value = roughness
    return m


mahogany = coat(common.pbr("mahogany", "dark_wood", scale=1.3, tint=(0.55, 0.38, 0.3), roughness_scale=0.7,
                           normal_strength=0.4), 0.35)
cherry = coat(common.pbr("cherry", "lacquered_cherry_wood", scale=1.0, tint=(0.75, 0.55, 0.45),
                         roughness_scale=0.8), 0.5, 0.08)
parquet = coat(common.pbr("parquet", "herringbone_parquet", scale=2.6, tint=(0.5, 0.37, 0.28),
                          roughness_scale=0.75, normal_strength=0.5), 0.45, 0.14)
coffers = common.pbr("coffers", "dark_paneled_wood", scale=2.2, tint=(0.62, 0.48, 0.4), normal_strength=0.9)
oxblood = common.pbr("oxblood", "leather_red_03", scale=0.5, tint=(0.7, 0.55, 0.5), normal_strength=0.9)


def tufted(m, spacing=0.11):
    """Deep-buttoned upholstery: pillows of leather between buttons on a diamond grid."""
    tree = m.node_tree
    sh = common.Shader(tree)
    bsdf = tree.nodes["Principled BSDF"]
    position = sh.node("ShaderNodeTexCoord").outputs["Object"]
    px, py, pz = sh.xyz(position)
    grid = sh.combine(sh.div(sh.add(px, pz), spacing), sh.div(sh.sub(px, pz), spacing), sh.div(py, spacing))
    cell = sh.node("ShaderNodeTexVoronoi", {"Vector": grid, "Scale": 1.0, "Randomness": 0.0}).outputs["Distance"]
    height = sh.math("POWER", sh.remap(cell, 0.0, 0.7), 0.6)
    normal_in = bsdf.inputs["Normal"].links[0].from_socket if bsdf.inputs["Normal"].is_linked else None
    bump = sh.node("ShaderNodeBump", {"Strength": 0.55, "Distance": 0.015, "Height": height})
    if normal_in is not None:
        sh.set(bump.inputs["Normal"], normal_in)
    sh.set(bsdf.inputs["Normal"], bump.outputs["Normal"])
    return m


tufted(oxblood)
desk_leather = common.pbr("desk leather", "brown_leather", scale=0.4, tint=(0.25, 0.42, 0.28),
                          normal_strength=0.5)
marble = coat(common.pbr("marble", "marble_01", scale=1.2, tint=(0.92, 0.9, 0.86), roughness_scale=0.45), 0.3)
soot = common.pbr("soot", "castle_wall_varriation", scale=0.9, tint=(0.1, 0.085, 0.075))
brass = common.metal("brass", (0.8, 0.6, 0.32), 0.28)
old_brass = common.metal("old brass", (0.55, 0.42, 0.24), 0.38)
gilt = common.metal("gilt", (0.88, 0.66, 0.3), 0.24)
iron = common.material("iron", (0.025, 0.025, 0.028), 0.42, metallic=0.7)
char = common.material("char", (0.02, 0.018, 0.016), 0.9)
dark = common.material("dark", (0.012, 0.01, 0.009), 0.7)
candles = common.Candles(CANDLE, power=7.0)


def book_material():
    """Leather and cloth bindings coloured per book, spines with gilt bands, title panels and lettering, and
    cream page edges, all from per-face attributes the book generator writes (tone, seed, part)."""
    m = bpy.data.materials.new("books")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)

    def attribute(name):
        return sh.node("ShaderNodeAttribute", attribute_name=name, attribute_type="GEOMETRY")

    tone = attribute("tone").outputs["Color"]
    seed = attribute("seed").outputs["Fac"]
    part = attribute("part").outputs["Fac"]
    uv = sh.node("ShaderNodeUVMap", uv_map="UVMap").outputs["UV"]
    u, v, _ = sh.xyz(uv)
    position = sh.node("ShaderNodeTexCoord").outputs["Object"]

    spine = sh.math("LESS_THAN", part, 0.5)
    pages = sh.math("GREATER_THAN", part, 1.5)

    def band(centre, half):
        return sh.math("LESS_THAN", sh.math("ABSOLUTE", sh.sub(v, centre)), half)

    def between(value, lo, hi):
        return sh.mul(sh.math("GREATER_THAN", value, lo), sh.math("LESS_THAN", value, hi))

    grain = sh.add(0.72, sh.mul(sh.noise(position, 90.0, 4.0, 0.6), 0.55))
    wear = sh.add(0.85, sh.mul(sh.noise(position, 7.0, 3.0), 0.3))
    base = sh.scale_colour(tone, sh.mul(grain, wear))

    ends = sh.math("MAXIMUM", band(0.06, 0.006), band(0.94, 0.006))
    ends = sh.mul(ends, sh.math("GREATER_THAN", seed, 0.22))
    ribs = sh.math("MAXIMUM", sh.math("MAXIMUM", band(0.3, 0.005), band(0.48, 0.005)), band(0.66, 0.005))
    ribs = sh.mul(ribs, sh.math("GREATER_THAN", seed, 0.62))
    label = sh.mul(between(v, 0.71, 0.81), between(seed, 0.08, 0.5))
    lettering_area = sh.math("MAXIMUM", sh.mul(between(v, 0.735, 0.785), label),
                             sh.mul(between(v, 0.57, 0.62), between(seed, 0.5, 0.92)))
    letters = sh.math("GREATER_THAN", sh.noise(sh.combine(sh.mul(u, 6.0), sh.mul(v, 60.0), sh.mul(seed, 50.0)),
                                               3.0, 2.0), 0.5)
    lettering = sh.mul(sh.mul(lettering_area, letters), between(u, 0.18, 0.82))
    gold = sh.mul(spine, sh.math("MAXIMUM", sh.math("MAXIMUM", ends, ribs), lettering))

    label_colour = sh.mix(sh.math("GREATER_THAN", seed, 0.3), (0.012, 0.01, 0.01), (0.16, 0.02, 0.018))
    colour = sh.mix(sh.mul(label, spine), base, label_colour)
    paper = sh.scale_colour(sh.combine(0.62, 0.55, 0.42),
                            sh.add(0.75, sh.mul(sh.noise(sh.mul(position, 1.0), 400.0, 1.0), 0.35)))
    colour = sh.mix(pages, colour, paper)
    roughness = sh.add(sh.mul(pages, 0.4), sh.add(0.42, sh.mul(seed, 0.25)))
    binding = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": colour, "Roughness": roughness})
    leather_normal = common.image_node(tree, os.path.join(common.TEXTURES, "brown_leather",
                                                          "brown_leather_nor_gl.jpg"), False, "BOX",
                                       sh.vec("SCALE", position, scale=4.0))
    nmap = sh.node("ShaderNodeNormalMap", {"Color": leather_normal.outputs["Color"], "Strength": 0.6})
    sh.set(binding.inputs["Normal"], nmap.outputs["Normal"])
    foil = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": (0.85, 0.62, 0.28), "Metallic": 1.0,
                                                "Roughness": 0.3})
    mix = sh.node("ShaderNodeMixShader", {"Fac": gold})
    sh.set(mix.inputs[1], binding.outputs[0])
    sh.set(mix.inputs[2], foil.outputs[0])
    sh.output(mix.outputs[0])
    return m


def rug_material(width, length):
    """A Persian rug: guard stripes with a small repeat, a navy main border with a running vine and blossoms, a
    madder field woven all over with a fine lattice, a lobed central medallion with pendants and corner
    spandrels, all a little faded, with a wool pile."""
    m = bpy.data.materials.new("rug")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    uv = sh.node("ShaderNodeUVMap", uv_map="UVMap").outputs["UV"]
    u, v, _ = sh.xyz(uv)
    x = sh.mul(u, width)
    y = sh.mul(v, length)
    ex = sh.math("MINIMUM", x, sh.sub(width, x))
    ey = sh.math("MINIMUM", y, sh.sub(length, y))
    edge = sh.math("MINIMUM", ex, ey)
    along, _, _ = sh.xyz(sh.mix(sh.math("LESS_THAN", ex, ey), sh.combine(x, x, x), sh.combine(y, y, y)))
    cx, cy = sh.sub(x, width / 2), sh.sub(y, length / 2)

    madder = (0.17, 0.028, 0.024)
    rose = (0.27, 0.075, 0.05)
    navy = (0.014, 0.022, 0.055)
    ivory = (0.42, 0.36, 0.25)
    gold = (0.36, 0.23, 0.075)
    teal = (0.03, 0.08, 0.075)

    def lt(a, b):
        return sh.math("LESS_THAN", a, b)

    def gt(a, b):
        return sh.math("GREATER_THAN", a, b)

    def wave(value, period):
        return sh.math("SINE", sh.mul(value, 2 * math.pi / period))

    # Field: the woven quatrefoil at a small scale, and a diagonal lattice of tiny motifs.
    weave = common.image_node(tree, os.path.join(common.TEXTURES, "quatrefoil_jacquard_fabric",
                                                 "quatrefoil_jacquard_fabric_diff.jpg"), True, "FLAT",
                              sh.combine(sh.div(x, 0.32), sh.div(y, 0.32), 0.0))
    pattern, _, _ = sh.xyz(weave.outputs["Color"])
    field = sh.mix(sh.remap(pattern, 0.12, 0.55), madder, rose)
    d1, d2 = sh.add(x, y), sh.sub(x, y)
    lattice = sh.mul(wave(d1, 0.16), wave(d2, 0.16))
    field = sh.mix(gt(lattice, 0.86), field, navy)
    field = sh.mix(lt(lattice, -0.9), field, ivory)
    trellis = lt(sh.math("ABSOLUTE", wave(d1, 0.32)), 0.06)
    field = sh.mix(sh.mul(trellis, 0.6), field, gold)

    # An all-over repeat on a diamond grid: eight-pointed navy stars edged in gold, each holding a rose flower
    # whose petals sit between the star's points around an ivory heart, linked by the lattice, with small
    # palmettes between.
    gx = sh.div(sh.add(cx, cy), 0.42)
    gy = sh.div(sh.sub(cx, cy), 0.42)
    cell = sh.node("ShaderNodeTexVoronoi", {"Vector": sh.combine(gx, gy, 0.0), "Scale": 1.0, "Randomness": 0.0},
                   voronoi_dimensions="2D").outputs["Distance"]
    angle = sh.math("ARCTAN2", sh.sub(sh.math("FRACT", sh.add(gx, 0.5)), 0.5),
                    sh.sub(sh.math("FRACT", sh.add(gy, 0.5)), 0.5))
    spikes = sh.math("COSINE", sh.mul(angle, 8.0))
    star_edge = sh.add(0.2, sh.mul(spikes, 0.065))
    rosette = sh.mix(lt(cell, sh.add(star_edge, 0.022)), field, gold)
    rosette = sh.mix(lt(cell, star_edge), rosette, navy)
    rosette = sh.mix(lt(cell, sh.sub(0.1, sh.mul(spikes, 0.032))), rosette, rose)
    rosette = sh.mix(lt(cell, 0.034), rosette, ivory)
    between = sh.mul(gt(cell, 0.47), lt(cell, 0.55))
    medallion = sh.mix(sh.mul(between, gt(pattern, 0.35)), rosette, teal)

    # Borders from the outside in: ivory selvedge, navy guard with dots, gold line, the main border, gold
    # line, rose guard, navy line.
    t = sh.div(sh.sub(edge, 0.1), 0.24)                      # 0…1 across the main border
    vine_line = sh.add(0.5, sh.mul(wave(along, 0.19), 0.3))
    vine = lt(sh.math("ABSOLUTE", sh.sub(t, vine_line)), 0.05)
    blossom = gt(sh.mul(sh.math("COSINE", sh.mul(along, 2 * math.pi / 0.19)),
                        sh.math("SINE", sh.mul(t, math.pi))), 0.78)
    leaf = gt(sh.mul(sh.math("COSINE", sh.add(sh.mul(along, 2 * math.pi / 0.19), math.pi)),
                     sh.math("SINE", sh.mul(t, math.pi))), 0.86)
    border = sh.mix(sh.remap(pattern, 0.2, 0.6), navy, (0.025, 0.035, 0.08))
    border = sh.mix(vine, border, ivory)
    border = sh.mix(blossom, border, rose)
    border = sh.mix(leaf, border, teal)
    dots = lt(sh.math("ABSOLUTE", wave(along, 0.055)), 0.35)
    guard = sh.mix(dots, navy, gold)
    colour = medallion
    for limit, value in ((0.43, navy), (0.41, sh.mix(dots, rose, ivory)), (0.375, gold), (0.36, border),
                         (0.1, gold), (0.085, guard), (0.05, ivory), (0.03, navy)):
        colour = sh.mix(lt(edge, limit), colour, value if isinstance(value, bpy.types.NodeSocket)
                        else sh.combine(*value))
    # Age: a little faded and patchy, darker where feet don't go.
    fade = sh.add(0.8, sh.mul(sh.noise(sh.combine(x, y, 0.0), 0.9, 4.0, 0.55), 0.35))
    colour = sh.scale_colour(colour, fade)
    pile = sh.noise(sh.combine(sh.mul(x, 1.0), sh.mul(y, 1.0), 0.0), 900.0, 2.0)
    colour = sh.scale_colour(colour, sh.add(0.85, sh.mul(pile, 0.3)))
    wool = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": colour, "Roughness": 0.95, "Sheen Weight": 0.8,
                                                "Sheen Roughness": 0.5})
    normal = common.image_node(tree, os.path.join(common.TEXTURES, "quatrefoil_jacquard_fabric",
                                                  "quatrefoil_jacquard_fabric_nor_gl.jpg"), False, "FLAT",
                               sh.combine(sh.div(x, 0.11), sh.div(y, 0.11), 0.0))
    nmap = sh.node("ShaderNodeNormalMap", {"Color": normal.outputs["Color"], "Strength": 0.7})
    sh.set(wool.inputs["Normal"], nmap.outputs["Normal"])
    sh.output(wool.outputs[0])
    return m


def painting_material():
    """A dusky old landscape under yellowed varnish: a pale sky, hills, a lake, cracked paint."""
    m = bpy.data.materials.new("painting")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    uv = sh.node("ShaderNodeUVMap", uv_map="UVMap").outputs["UV"]
    u, v, _ = sh.xyz(uv)
    horizon = sh.add(0.42, sh.mul(sh.sub(sh.noise(sh.combine(sh.mul(u, 2.0), 0.0, 0.0), 1.5, 3.0), 0.5), 0.35))
    land = sh.math("LESS_THAN", v, horizon)
    sky = sh.mix(sh.remap(v, 0.4, 1.0), (0.55, 0.42, 0.22), (0.12, 0.13, 0.14))
    clouds = sh.noise(sh.combine(sh.mul(u, 3.0), sh.mul(v, 6.0), 0.0), 2.0, 6.0, 0.6)
    sky = sh.mix(sh.mul(sh.remap(clouds, 0.5, 0.7), 0.5), sky, (0.6, 0.5, 0.33))
    hills = sh.mix(sh.noise(sh.combine(sh.mul(u, 8.0), sh.mul(v, 8.0), 1.0), 1.0, 6.0), (0.03, 0.035, 0.015),
                   (0.11, 0.09, 0.03))
    lake = sh.mul(sh.math("LESS_THAN", v, 0.26), sh.math("GREATER_THAN", v, 0.17))
    hills = sh.mix(lake, hills, (0.3, 0.26, 0.16))
    colour = sh.mix(land, sky, hills)
    crackle = sh.node("ShaderNodeTexVoronoi", {"Vector": sh.combine(sh.mul(u, 1.6), v, 0.0), "Scale": 90.0},
                      feature="DISTANCE_TO_EDGE").outputs["Distance"]
    colour = sh.scale_colour(colour, sh.add(0.55, sh.mul(sh.remap(crackle, 0.0, 0.06), 0.45)))
    paint = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": colour, "Roughness": 0.35, "Coat Weight": 0.6,
                                                 "Coat Roughness": 0.2, "Coat Tint": (0.9, 0.75, 0.5, 1)})
    sh.output(paint.outputs[0])
    return m


def globe_material():
    """An antique globe: parchment seas, olive-brown land, a graticule, under yellowed varnish."""
    m = bpy.data.materials.new("globe")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    position = sh.vec("NORMALIZE", sh.node("ShaderNodeTexCoord").outputs["Object"])
    x, y, z = sh.xyz(position)
    land = sh.math("GREATER_THAN", sh.noise(sh.vec("SCALE", position, scale=1.3), 1.4, 6.0, 0.55), 0.53)
    sea = sh.mix(sh.noise(position, 6.0, 3.0), (0.42, 0.36, 0.22), (0.5, 0.44, 0.27))
    colour = sh.mix(land, sea, (0.22, 0.2, 0.08))
    latitude = sh.math("ARCSINE", z)
    longitude = sh.math("ARCTAN2", y, x)
    lines = sh.math("MAXIMUM", sh.math("LESS_THAN", sh.math("ABSOLUTE", sh.math("SINE", sh.mul(latitude, 6.0))),
                                       0.03),
                    sh.math("LESS_THAN", sh.math("ABSOLUTE", sh.math("SINE", sh.mul(longitude, 6.0))), 0.03))
    colour = sh.mix(sh.mul(lines, 0.6), colour, (0.15, 0.1, 0.05))
    paint = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": colour, "Roughness": 0.4, "Coat Weight": 0.8,
                                                 "Coat Roughness": 0.1, "Coat Tint": (0.95, 0.8, 0.55, 1)})
    sh.output(paint.outputs[0])
    return m


def fire_material():
    """Flames that lick upwards in ragged tongues: noise stretched upright (different in every flame), cut away
    more and more towards the top, yellow at the root and deep orange at the tips."""
    m = bpy.data.materials.new("fire flame")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    coords = sh.node("ShaderNodeTexCoord")
    _, _, z = sh.xyz(coords.outputs["Generated"])           # 0 at the root, 1 at the tip
    seed = sh.node("ShaderNodeObjectInfo").outputs["Random"]
    stretched = sh.vec("MULTIPLY", coords.outputs["Object"], (4.5, 4.5, 1.4))
    tongues = sh.noise(sh.vec("ADD", stretched, sh.combine(sh.mul(seed, 17.0), sh.mul(seed, 5.0), 0.0)), 1.0, 3.0,
                       0.55)
    shown = sh.remap(sh.sub(tongues, sh.add(0.3, sh.mul(z, 0.42))), 0.0, 0.1, smooth=True)
    hot = sh.blackbody(sh.add(1350.0, sh.mul(sh.math("POWER", sh.sub(1.0, z), 1.5), 1350.0)))
    emission = sh.node("ShaderNodeEmission", {"Color": hot, "Strength": sh.mul(sh.sub(1.0, sh.mul(z, 0.6)), 4.0)})
    clear = sh.node("ShaderNodeBsdfTransparent")
    mix = sh.node("ShaderNodeMixShader", {"Fac": shown})
    sh.set(mix.inputs[1], clear.outputs[0])
    sh.set(mix.inputs[2], emission.outputs[0])
    sh.output(mix.outputs[0])
    return m


def ember_material():
    """Charred logs with glowing cracks."""
    m = bpy.data.materials.new("embers")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    position = sh.node("ShaderNodeTexCoord").outputs["Object"]
    cracks = sh.node("ShaderNodeTexVoronoi", {"Vector": position, "Scale": 28.0},
                     feature="DISTANCE_TO_EDGE").outputs["Distance"]
    glow = sh.mul(sh.remap(cracks, 0.02, 0.0), sh.remap(sh.noise(position, 6.0, 3.0), 0.5, 0.8))
    emission = sh.node("ShaderNodeEmission", {"Color": sh.blackbody(1100.0), "Strength": sh.mul(glow, 2.5)})
    base = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": (0.015, 0.012, 0.01), "Roughness": 0.95})
    add = sh.node("ShaderNodeAddShader")
    sh.set(add.inputs[0], base.outputs[0])
    sh.set(add.inputs[1], emission.outputs[0])
    sh.output(add.outputs[0])
    return m


books = book_material()

# ---------------------------------------------------------------------------------------------------------
# Books

PALETTE = [  # (colour, weight): leathers and cloths, darkened by age
    ((0.16, 0.025, 0.02), 6),   # oxblood
    ((0.09, 0.018, 0.016), 4),  # dark red
    ((0.035, 0.07, 0.04), 4),   # forest green
    ((0.02, 0.03, 0.08), 4),    # navy
    ((0.22, 0.11, 0.05), 5),    # tan calf
    ((0.09, 0.045, 0.022), 6),  # brown
    ((0.018, 0.015, 0.013), 3), # black
    ((0.32, 0.25, 0.14), 2),    # vellum
    ((0.07, 0.02, 0.04), 2),    # plum
    ((0.05, 0.06, 0.06), 2),    # slate cloth
    ((0.14, 0.1, 0.03), 2),     # olive
]
COLOURS = [c for c, w in PALETTE for _ in range(w)]


def vary(colour, amount=0.18):
    k = 1 + rng.uniform(-amount, amount)
    return tuple(max(0.0, min(1.0, c * k * (1 + rng.uniform(-0.06, 0.06)))) for c in colour)


SPINE_PARTS = {"-x": 1, "+x": 1, "-y": 2, "+y": 0, "-z": 2, "+z": 2}
COVER_PARTS = {"-x": 1, "+x": 1, "-y": 2, "+y": 1, "-z": 1, "+z": 1}


def fill_shelf(builder, to_world, u0, u1, z0, room, depth_front):
    """Books along one shelf from u0 to u1, standing on z0 with `room` of headroom; their spines face the room
    a little behind depth_front."""
    u = u0 + rng.uniform(0.0, 0.03)
    count = 0
    while u < u1 - 0.02:
        roll = rng.random()
        if roll < 0.035:
            u += rng.uniform(0.04, 0.16)
            continue
        if roll < 0.07 and u1 - u > 0.4:  # a stack lying flat
            length = rng.uniform(0.2, min(0.3, room - 0.02))
            z = z0
            for _ in range(rng.randint(2, 5)):
                thick = rng.uniform(0.025, 0.06)
                if z + thick > z0 + room - 0.02:
                    break
                d = rng.uniform(0.17, 0.24)
                colour = vary(rng.choice(COLOURS))
                shift = rng.uniform(-0.015, 0.015)
                builder.box((u + shift, depth_front - d, z), (u + shift + length, depth_front - 0.01, z + thick),
                            to_world, COVER_PARTS, tone=colour, seed=rng.random())
                z += thick
                count += 1
            u += length + rng.uniform(0.01, 0.03)
            continue
        in_set = rng.random() < 0.45
        volumes = rng.randint(3, 14) if in_set else 1
        colour = rng.choice(COLOURS)
        height = min(room - 0.015, max(0.15, rng.uniform(0.55, 0.92) * room))
        thick = math.exp(rng.gauss(math.log(0.035), 0.35))
        seed = rng.random()
        depth = rng.uniform(0.16, 0.25) if height > 0.22 else rng.uniform(0.12, 0.18)
        for _ in range(volumes):
            t = thick * rng.uniform(0.9, 1.12) if in_set else math.exp(rng.gauss(math.log(0.035), 0.4))
            t = min(max(t, 0.012), 0.09)
            h = height if in_set else min(room - 0.015, max(0.15, rng.uniform(0.5, 0.95) * room))
            if u + t > u1:
                break
            tone = vary(colour, 0.06) if in_set else vary(rng.choice(COLOURS))
            s = seed if in_set else rng.random()
            back = depth_front - (depth if in_set else rng.uniform(0.14, 0.25)) - rng.uniform(0, 0.01)
            front = depth_front - rng.uniform(0.0, 0.025) if not in_set else depth_front - 0.008
            builder.box((u, back, z0), (u + t, front, z0 + h), to_world, SPINE_PARTS, tone=tone, seed=s)
            u += t + rng.uniform(0.0, 0.003)
            count += 1
        u += rng.uniform(0.0, 0.01)
    return count


# ---------------------------------------------------------------------------------------------------------
# Casework: bookcases, pilasters, gallery, railing, ceiling

case = common.MeshBuilder()
book_builder = common.MeshBuilder()
sconce_spots = []   # (wall, u, z) for sconces
book_count = 0


def case_box(builder, to_world, lo, hi, **kw):
    builder.box(lo, hi, to_world, **kw)


def run(wall, ua, ub, zb, zt, shelves, level):
    """A run of bookcase bays along `wall` from ua to ub, floor zb to top zt."""
    global book_count
    to_world = frame(wall)
    length = ub - ua
    bays = max(1, round((length - PILASTER) / 1.05))
    bay = (length - (bays + 1) * PILASTER) / bays
    base_h = 0.13 if level == 0 else 0.08
    frieze_h = 0.1
    case_box(case, to_world, (ua, 0.0, zb), (ub, 0.025, zt))                                   # back
    case_box(case, to_world, (ua, 0.0, zb), (ub, CASE_DEPTH + 0.02, zb + base_h))              # plinth
    case_box(case, to_world, (ua, 0.0, zb + base_h - 0.02), (ub, CASE_DEPTH + 0.035, zb + base_h))
    case_box(case, to_world, (ua, 0.0, zt - frieze_h), (ub, CASE_DEPTH + 0.03, zt))            # frieze
    case_box(case, to_world, (ua, 0.0, zt - frieze_h - 0.02), (ub, CASE_DEPTH + 0.045, zt - frieze_h + 0.01))
    inner_bottom, inner_top = zb + base_h, zt - frieze_h - 0.02
    pitch = (inner_top - inner_bottom) / shelves
    for k in range(1, shelves):
        z = inner_bottom + k * pitch
        case_box(case, to_world, (ua, 0.02, z - 0.024), (ub, CASE_DEPTH, z))
        case_box(case, to_world, (ua, CASE_DEPTH - 0.01, z - 0.04), (ub, CASE_DEPTH + 0.005, z))   # shelf lip
    for i in range(bays + 1):
        p = ua + i * (bay + PILASTER)
        case_box(case, to_world, (p, 0.0, zb), (p + PILASTER, CASE_DEPTH + 0.04, zt))
        case_box(case, to_world, (p - 0.012, 0.0, zb), (p + PILASTER + 0.012, CASE_DEPTH + 0.06, zb + base_h + 0.04))
        case_box(case, to_world, (p - 0.015, 0.0, zt - frieze_h - 0.06),
                 (p + PILASTER + 0.015, CASE_DEPTH + 0.065, zt - frieze_h))
        case_box(case, to_world, (p + 0.025, CASE_DEPTH + 0.04, zb + base_h + 0.1),
                 (p + PILASTER - 0.025, CASE_DEPTH + 0.05, zt - frieze_h - 0.12))                     # fluting strip
        if 0 < i < bays and i % 2 == 0:
            sconce_spots.append((wall, p + PILASTER / 2, zb + (2.2 if level == 0 else 1.35)))
    for i in range(bays):
        left = ua + PILASTER + i * (bay + PILASTER)
        for k in range(shelves):
            z = inner_bottom + k * pitch
            room = pitch - 0.024 - 0.01
            book_count += fill_shelf(book_builder, to_world, left + 0.005, left + bay - 0.005, z, room,
                                     CASE_DEPTH - 0.01)


ground_bottom, ground_top = FLOOR, GROUND_TOP
upper_bottom, upper_top = DECK_TOP, UPPER_TOP
for wall, (_, _, _, length) in WALLS.items():
    a, b = CASE_DEPTH, length - CASE_DEPTH
    if wall == "left":
        run(wall, a, FIRE_U[0], ground_bottom, ground_top, 7, 0)
        run(wall, FIRE_U[1], b, ground_bottom, ground_top, 7, 0)
    else:
        run(wall, a, b, ground_bottom, ground_top, 7, 0)
    run(wall, a, b, upper_bottom, upper_top, 6, 1)
    to_world = frame(wall)
    # corner posts
    for u in (0.0, length - CASE_DEPTH):
        case_box(case, to_world, (u, 0.0, FLOOR), (u + CASE_DEPTH, CASE_DEPTH + 0.04, UPPER_TOP))
    # gallery deck, fascia and soffit
    case_box(case, to_world, (0.0, 0.0, DECK_BOTTOM), (length, DECK_DEPTH, DECK_TOP))
    case_box(case, to_world, (DECK_DEPTH - 0.04, DECK_DEPTH - 0.03, DECK_BOTTOM - 0.09),
             (length - DECK_DEPTH + 0.04, DECK_DEPTH + 0.035, DECK_TOP + 0.03))
    case_box(case, to_world, (DECK_DEPTH - 0.04, DECK_DEPTH - 0.01, DECK_BOTTOM - 0.13),
             (length - DECK_DEPTH + 0.04, DECK_DEPTH + 0.05, DECK_BOTTOM - 0.09))
    # crown moulding and frieze up to the ceiling
    for (d, z0, z1) in ((CASE_DEPTH + 0.08, UPPER_TOP, UPPER_TOP + 0.1), (CASE_DEPTH + 0.16, UPPER_TOP + 0.1,
                                                                           UPPER_TOP + 0.22),
                        (CASE_DEPTH + 0.26, UPPER_TOP + 0.22, UPPER_TOP + 0.3), (0.05, UPPER_TOP + 0.3,
                                                                                 CEILING + 0.12)):
        case_box(case, to_world, (0.0, 0.0, z0), (length, d, z1))
    # A warm cove light hidden on the cornice, washing the coffered ceiling.
    x, y, _ = to_world((length / 2, CASE_DEPTH + 0.14, 0))
    light = common.area_light(f"cove {wall}", (x, y, UPPER_TOP + 0.32), (0, 0, facing(wall)),
                              (length - 1.2, 0.04), 160.0, (1.0, 0.72, 0.46))
    light.data.spread = r(140)

# Chimney breast between the ground cases on the left wall, with the fireplace opening cut into it.
left = frame("left")
mid_u = (FIRE_U[0] + FIRE_U[1]) / 2
case_box(case, left, (FIRE_U[0], 0.0, FLOOR), (FIRE_U[1], 0.3, DECK_BOTTOM))
case_box(case, left, (FIRE_U[0], 0.3, FLOOR), (mid_u - 0.5, 0.55, DECK_BOTTOM))
case_box(case, left, (mid_u + 0.5, 0.3, FLOOR), (FIRE_U[1], 0.55, DECK_BOTTOM))
case_box(case, left, (mid_u - 0.5, 0.3, FLOOR + 0.9), (mid_u + 0.5, 0.55, DECK_BOTTOM))

casework = case.build("casework", mahogany)
common.bevel(casework, 0.004)
shelf_books = book_builder.build("books", books)
print(f"{book_count} books")

# Gallery brackets under the deck, one per ground pilaster.
bracket_profile = [(0.0, 0.0), (0.62, 0.0), (0.6, -0.05)] + [
    (0.6 * math.cos(t) ** 0.6, -0.05 - 0.45 * (1 - math.cos(t)) ** 0.8) for t in
    [i / 10 * math.pi / 2 for i in range(1, 10)]] + [(0.0, -0.5)]


def extruded(name, profile, thickness):
    """A flat shape (y, z points, counter-clockwise) extruded along x."""
    n = len(profile)
    verts = [(-thickness / 2, y, z) for y, z in profile] + [(thickness / 2, y, z) for y, z in profile]
    faces = [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    common.fix_normals(mesh)
    return mesh


bracket = extruded("bracket", bracket_profile, 0.08)
for wall, (_, _, _, length) in WALLS.items():
    to_world = frame(wall)
    bays = []
    for u in [CASE_DEPTH + 0.05 + i * 1.07 for i in range(int((length - 2 * CASE_DEPTH) / 1.07) + 1)]:
        if wall == "left" and FIRE_U[0] - 0.1 < u < FIRE_U[1] + 0.1:
            continue
        x, y, _ = to_world((u, CASE_DEPTH + 0.04, 0))
        o = common.instance(f"bracket {wall} {u:.1f}", bracket, (x, y, DECK_BOTTOM), (0, 0, facing(wall)),
                            material_=mahogany)
        common.bevel(o, 0.003)

# Railing: turned balusters, handrail, newels.
baluster = common.lathe_mesh("baluster", [
    (0.022, 0.0), (0.022, 0.05), (0.016, 0.07), (0.02, 0.1), (0.03, 0.22), (0.034, 0.3), (0.026, 0.38),
    (0.013, 0.48), (0.012, 0.62), (0.017, 0.7), (0.013, 0.74), (0.02, 0.78), (0.02, 0.84)], 16)
newel = common.lathe_mesh("newel", [
    (0.07, 0.0), (0.07, 0.1), (0.055, 0.14), (0.055, 0.86), (0.075, 0.9), (0.075, 0.98), (0.05, 1.02),
    (0.06, 1.08), (0.0, 1.16)], 24)
rail = common.MeshBuilder()
for wall, (_, _, _, length) in WALLS.items():
    to_world = frame(wall)
    d = DECK_DEPTH - 0.05
    ua, ub = DECK_DEPTH - 0.05, length - DECK_DEPTH + 0.05
    rail.box((ua, d - 0.04, DECK_TOP + 0.9), (ub, d + 0.04, DECK_TOP + 0.97), to_world)
    rail.box((ua, d - 0.025, DECK_TOP + 0.03), (ub, d + 0.025, DECK_TOP + 0.08), to_world)
    count = int((ub - ua) / 0.14)
    for i in range(1, count):
        x, y, _ = to_world((ua + i * (ub - ua) / count, d, 0))
        common.instance(f"baluster {wall} {i}", baluster, (x, y, DECK_TOP + 0.075), material_=mahogany)
    x, y, _ = to_world((ua, d, 0))
    common.instance(f"newel {wall}", newel, (x, y, DECK_TOP), material_=mahogany)
handrail = rail.build("handrail", mahogany)
common.bevel(handrail, 0.012, 3)

# Ceiling: coffered panels around the lantern, a gilt-edged upstand, and the iron-and-glass vault.
lx0, lx1, ly0, ly1 = LANTERN
ceiling = common.MeshBuilder()
for lo, hi in (((X0, ly1, CEILING), (X1, Y1, CEILING + 0.12)), ((X0, Y0, CEILING), (X1, ly0, CEILING + 0.12)),
               ((X0, ly0, CEILING), (lx0, ly1, CEILING + 0.12)), ((lx1, ly0, CEILING), (X1, ly1, CEILING + 0.12))):
    ceiling.box(lo, hi)
common.bevel(ceiling.build("ceiling", coffers), 0.004)
upstand = common.MeshBuilder()
t = 0.12
for lo, hi in (((lx0 - t, ly0 - t, CEILING - 0.08), (lx1 + t, ly0, SPRING)),
               ((lx0 - t, ly1, CEILING - 0.08), (lx1 + t, ly1 + t, SPRING)),
               ((lx0 - t, ly0, CEILING - 0.08), (lx0, ly1, SPRING)),
               ((lx1, ly0, CEILING - 0.08), (lx1 + t, ly1, SPRING))):
    upstand.box(lo, hi)
common.bevel(upstand.build("upstand", mahogany), 0.006)
gilt_edge = common.MeshBuilder()
for lo, hi in (((lx0 - 0.02, ly0 - 0.02, CEILING - 0.12), (lx1 + 0.02, ly0 + 0.01, CEILING - 0.07)),
               ((lx0 - 0.02, ly1 - 0.01, CEILING - 0.12), (lx1 + 0.02, ly1 + 0.02, CEILING - 0.07)),
               ((lx0 - 0.02, ly0, CEILING - 0.12), (lx0 + 0.01, ly1, CEILING - 0.07)),
               ((lx1 - 0.01, ly0, CEILING - 0.12), (lx1 + 0.02, ly1, CEILING - 0.07))):
    gilt_edge.box(lo, hi)
common.bevel(gilt_edge.build("gilt edge", gilt), 0.008, 3)

half = (lx1 - lx0) / 2
radius = (half * half + RISE * RISE) / (2 * RISE)
centre_z = SPRING + RISE - radius
theta = math.asin(half / radius)


def arc_point(a, rad=radius):
    return (rad * math.sin(a), centre_z + rad * math.cos(a))


vault = common.MeshBuilder()
ribs = 11
for i in range(ribs):
    y = ly0 + (ly1 - ly0) * i / (ribs - 1)
    w = 0.06 if i in (0, ribs - 1) else 0.035
    for k in range(24):
        a0, a1 = -theta + 2 * theta * k / 24, -theta + 2 * theta * (k + 1) / 24
        (x0, z0), (x1, z1) = arc_point(a0), arc_point(a1)
        (x0o, z0o), (x1o, z1o) = arc_point(a0, radius + 0.08), arc_point(a1, radius + 0.08)
        vault.quad([(x0, y - w, z0), (x1, y - w, z1), (x1, y + w, z1), (x0, y + w, z0)])
        vault.quad([(x0o, y - w, z0o), (x0o, y + w, z0o), (x1o, y + w, z1o), (x1o, y - w, z1o)])
        vault.quad([(x0, y - w, z0), (x0o, y - w, z0o), (x1o, y - w, z1o), (x1, y - w, z1)])
        vault.quad([(x0, y + w, z0), (x1, y + w, z1), (x1o, y + w, z1o), (x0o, y + w, z0o)])
for a in [-theta + 2 * theta * k / 6 for k in range(7)]:   # purlins along the vault
    x, z = arc_point(a)
    vault.box((x - 0.025, ly0, z - 0.02), (x + 0.025, ly1, z + 0.05))
for y in (ly0, ly1):                                       # glazing bars in the end walls
    for k in range(1, 10):
        x = lx0 + (lx1 - lx0) * k / 10
        top = centre_z + math.sqrt(max(0.0, radius * radius - x * x))
        vault.box((x - 0.015, y - 0.015, SPRING), (x + 0.015, y + 0.015, top))
vault.build("vault", iron)

# Floor
common.box("floor", (0, (Y0 + Y1) / 2, FLOOR - 0.05), (X1 - X0, Y1 - Y0, 0.1), parquet)

# ---------------------------------------------------------------------------------------------------------
# Candle sconces on the pilasters

for n, (wall, u, z) in enumerate(sconce_spots):
    if wall == "left" and FIRE_U[0] - 0.3 < u < FIRE_U[1] + 0.3 and z < DECK_BOTTOM:
        continue
    x, y, _ = frame(wall)((u, CASE_DEPTH + 0.05, 0))
    common.candle_sconce(candles, f"sconce {n}", (x, y, z - 0.12), facing(wall), brass)

# Where the shelves fall between the sconces' pools, a faint hidden wash under the gallery and the cornice keeps
# the books' colour from sinking into black (no fixture shows; the candles stay the light you see).
for wall, (_, _, _, length) in WALLS.items():
    to_world = frame(wall)
    for z, d, power in ((DECK_BOTTOM - 0.16, CASE_DEPTH + 0.3, 20.0), (UPPER_TOP - 0.05, CASE_DEPTH + 0.12, 15.0)):
        x, y, _ = to_world((length / 2, d, 0))
        light = common.area_light(f"wash {wall} {z:.1f}", (x, y, z), (r(-35), 0, facing(wall)),
                                  (length - 1.0, 0.05), power, CANDLE)
        light.data.spread = r(120)
        light.visible_glossy = False

# ---------------------------------------------------------------------------------------------------------
# Fireplace

fx = X0 + 0.55
fy = Y0 + (FIRE_U[0] + FIRE_U[1]) / 2
opening_w, opening_h = 1.0, 0.9
mantel_z = FLOOR + 1.22
surround = common.MeshBuilder()
for lo, hi in (
        ((0.0, -0.95, FLOOR), (0.12, -opening_w / 2, mantel_z - 0.14)),            # jambs
        ((0.0, opening_w / 2, FLOOR), (0.12, 0.95, mantel_z - 0.14)),
        ((0.0, -0.95, FLOOR + opening_h), (0.12, 0.95, mantel_z - 0.14)),          # frieze
        ((0.0, -1.05, mantel_z - 0.14), (0.22, 1.05, mantel_z - 0.08)),            # mantel moulding
        ((0.0, -1.1, mantel_z - 0.08), (0.28, 1.1, mantel_z)),                     # mantel shelf
        ((0.0, -0.98, FLOOR), (0.16, -0.82, FLOOR + 0.12)),                        # plinth blocks
        ((0.0, 0.82, FLOOR), (0.16, 0.98, FLOOR + 0.12)),
        ((0.12, -0.92, mantel_z - 0.34), (0.16, -0.78, mantel_z - 0.16)),          # corbels
        ((0.12, 0.78, mantel_z - 0.34), (0.16, 0.92, mantel_z - 0.16))):
    surround.box((fx + lo[0], fy + lo[1], lo[2]), (fx + hi[0], fy + hi[1], hi[2]))
common.bevel(surround.build("surround", marble), 0.006, 3)
common.box("hearth", (fx + 0.42, fy, FLOOR + 0.02), (0.7, 2.2, 0.04), marble, bevel=0.005)
firebox = common.MeshBuilder()
for lo, hi in (((-0.25, -opening_w / 2, FLOOR), (-0.22, opening_w / 2, FLOOR + opening_h)),      # back
               ((-0.25, -opening_w / 2 - 0.02, FLOOR), (0.02, -opening_w / 2, FLOOR + opening_h)),
               ((-0.25, opening_w / 2, FLOOR), (0.02, opening_w / 2 + 0.02, FLOOR + opening_h)),
               ((-0.25, -opening_w / 2, FLOOR + opening_h - 0.02), (0.02, opening_w / 2, FLOOR + opening_h))):
    firebox.box((fx + lo[0], fy + lo[1], lo[2]), (fx + hi[0], fy + hi[1], hi[2]))
firebox.build("firebox", soot)
common.box("firebox floor", (fx - 0.1, fy, FLOOR + 0.01), (0.28, opening_w, 0.02), soot)
embers = ember_material()
# Two logs side by side across the grate and a third laid over them, each a little askew.
for i, (dx, dy, dz, yaw, length) in enumerate(((-0.15, -0.02, 0.075, 5, 0.62), (-0.065, 0.03, 0.07, -7, 0.56),
                                               (-0.11, 0.05, 0.155, 13, 0.5))):
    common.cylinder(f"log {i}", (fx + dx, fy + dy, FLOOR + dz), 0.05, length, embers, 20, (r(90), 0, r(yaw)))
common.cylinder("grate", (fx - 0.06, fy, FLOOR + 0.04), 0.012, 0.6, iron, 12, (r(90), 0, 0))
flames = common.flame_mesh("fire flame mesh", 1.0, 0.25)
fire_flame = fire_material()
for i in range(11):
    h = rng.uniform(0.16, 0.4)
    common.instance(f"flame {i}", flames, (fx - 0.1 + rng.uniform(-0.04, 0.04), fy + rng.uniform(-0.24, 0.24),
                                           FLOOR + 0.12), (rng.uniform(-0.2, 0.2), rng.uniform(-0.2, 0.2), 0),
                    (h * rng.uniform(0.4, 0.65), h * rng.uniform(0.4, 0.65), h), fire_flame)
# The firelight: a small light among the logs for the glow inside the firebox, and a warm panel across the
# opening facing the room for the light the fire throws out. The panel stays out of reflections, so the polished
# floor and the leather mirror the flames themselves, not a rectangle.
common.point_light("fire", (fx - 0.1, fy, FLOOR + 0.22), 8.0, FIRE, 0.1)
fire_glow = common.area_light("fire glow", (fx + 0.02, fy, FLOOR + 0.35), (0, r(-90), 0), (0.5, 0.8), 100.0, FIRE)
fire_glow.visible_glossy = False

# Over the mantel: a landscape in a gilt frame.
paint_w, paint_h, paint_z = 1.5, 1.05, mantel_z + 0.75
painting = common.MeshBuilder()
painting.quad([(fx + 0.03, fy - paint_w / 2, paint_z - paint_h / 2),
               (fx + 0.03, fy + paint_w / 2, paint_z - paint_h / 2),
               (fx + 0.03, fy + paint_w / 2, paint_z + paint_h / 2),
               (fx + 0.03, fy - paint_w / 2, paint_z + paint_h / 2)])
painting.build("painting", painting_material())
frame_box = common.MeshBuilder()
fw = 0.11
for lo, hi in (((0.0, -paint_w / 2 - fw, paint_z - paint_h / 2 - fw), (0.08, paint_w / 2 + fw,
                                                                      paint_z - paint_h / 2)),
               ((0.0, -paint_w / 2 - fw, paint_z + paint_h / 2), (0.08, paint_w / 2 + fw,
                                                                  paint_z + paint_h / 2 + fw)),
               ((0.0, -paint_w / 2 - fw, paint_z - paint_h / 2), (0.08, -paint_w / 2, paint_z + paint_h / 2)),
               ((0.0, paint_w / 2, paint_z - paint_h / 2), (0.08, paint_w / 2 + fw, paint_z + paint_h / 2))):
    frame_box.box((fx + lo[0], fy + lo[1], lo[2]), (fx + hi[0], fy + hi[1], hi[2]))
common.bevel(frame_box.build("frame", gilt), 0.025, 4)

# Candlesticks on the mantel.
stick = common.lathe_mesh("candlestick", [(0.0, 0.0), (0.06, 0.0), (0.06, 0.012), (0.03, 0.03), (0.016, 0.06),
                                          (0.022, 0.1), (0.012, 0.16), (0.016, 0.22), (0.011, 0.26),
                                          (0.028, 0.27), (0.028, 0.285), (0.0, 0.285)], 24)
for side in (-0.85, 0.85):
    base = (fx + 0.15, fy + side, mantel_z)
    common.instance(f"candlestick {side}", stick, base, material_=brass)
    candles.candle(f"mantel candle {side}", (base[0], base[1], mantel_z + 0.285), 0.18, 0.012, power=5.0)

# ---------------------------------------------------------------------------------------------------------
# Furniture


def chesterfield(name, location, rotation, width):
    """A buttoned leather armchair (or sofa, if wide) facing local +Y."""
    root = bpy.data.objects.new(name, None)
    root.location = location
    root.rotation_euler = (0, 0, rotation)
    scene.collection.objects.link(root)
    arm = 0.2
    parts = [
        common.box(name + " base", (0, 0.02, 0.24), (width, 0.86, 0.28), oxblood, bevel=0.03),
        common.box(name + " seat", (0, 0.08, 0.44), (width - 2 * arm, 0.66, 0.14), oxblood, bevel=0.05,
                   segments=5),
        common.box(name + " back", (0, -0.3, 0.6), (width, 0.24, 0.48), oxblood, bevel=0.04),
        common.box(name + " arm l", (-(width / 2 - arm / 2), 0.02, 0.53), (arm, 0.86, 0.3), oxblood, bevel=0.04),
        common.box(name + " arm r", (width / 2 - arm / 2, 0.02, 0.53), (arm, 0.86, 0.3), oxblood, bevel=0.04),
        common.cylinder(name + " roll l", (-(width / 2 - 0.09), 0.02, 0.7), 0.11, 0.9, oxblood, 32,
                        (r(90), 0, 0)),
        common.cylinder(name + " roll r", (width / 2 - 0.09, 0.02, 0.7), 0.11, 0.9, oxblood, 32, (r(90), 0, 0)),
        common.cylinder(name + " roll back", (0, -0.31, 0.84), 0.11, width - 0.1, oxblood, 32, (0, r(90), 0)),
    ]
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(common.sphere(f"{name} foot {sx}{sy}", (sx * (width / 2 - 0.08), sy * 0.36 + 0.02, 0.05),
                                       0.05, cherry, 16))
    for part in parts:
        part.parent = root
    return root


# A pair flanking the hearth, turned a little towards the room.
chesterfield("armchair 1", (X0 + 1.6, fy - 1.6, FLOOR), r(-22), 1.0)
chesterfield("armchair 2", (X0 + 1.6, fy + 1.6, FLOOR), r(202), 1.0)
chesterfield("sofa", (0.2, Y0 + 1.75, FLOOR), r(0), 2.3)

# Side table beside the first armchair, with a candelabrum.
table_top = (X0 + 2.45, fy - 2.25, FLOOR + 0.6)
common.cylinder("side table top", table_top, 0.3, 0.03, cherry, 48)
common.instance("side table leg", common.lathe_mesh("pedestal", [(0.18, 0.0), (0.18, 0.02), (0.05, 0.08),
                                                                 (0.035, 0.3), (0.05, 0.5), (0.08, 0.57),
                                                                 (0.0, 0.585)], 24),
                (table_top[0], table_top[1], FLOOR), material_=cherry)
common.candelabrum(candles, "side candelabrum", (table_top[0], table_top[1] - 0.08, table_top[2] + 0.015),
                   old_brass, arms=3, height=0.42)


# Partner's desk on the right, a reading table ahead, a globe.
desk = (X1 - 1.75, 1.6, FLOOR)
for side in (-1, 1):
    common.box(f"desk pedestal {side}", (desk[0], desk[1] + side * 0.55, FLOOR + 0.37), (0.85, 0.5, 0.72), cherry,
               bevel=0.006)
    for k in range(3):
        common.box(f"desk drawer {side} {k}", (desk[0] - 0.43, desk[1] + side * 0.55, FLOOR + 0.15 + k * 0.21),
                   (0.02, 0.42, 0.17), cherry, bevel=0.004)
        common.cylinder(f"desk pull {side} {k}", (desk[0] - 0.45, desk[1] + side * 0.55, FLOOR + 0.17 + k * 0.21),
                        0.012, 0.03, brass, 12, (0, r(90), 0))
common.box("desk top", (desk[0], desk[1], FLOOR + 0.755), (0.95, 1.7, 0.035), cherry, bevel=0.008)
common.box("desk leather", (desk[0], desk[1], FLOOR + 0.773), (0.75, 1.5, 0.002), desk_leather)
for dy in (-0.62, -0.38):  # a pair of candlesticks at the far end of the desk
    common.candelabrum(candles, f"desk candlestick {dy}", (desk[0] + 0.2, desk[1] + dy, FLOOR + 0.775), brass,
                       arms=1, height=0.3)
for k, (dz, colour) in enumerate(((0.0, (0.12, 0.03, 0.02)), (0.04, (0.03, 0.05, 0.03)), (0.075,
                                                                                            (0.2, 0.1, 0.05)))):
    common.box(f"desk book {k}", (desk[0] - 0.05, desk[1] + 0.35, FLOOR + 0.795 + dz), (0.24 - k * 0.02, 0.17,
                                                                                       0.035),
               common.material(f"desk book {k}", colour, 0.5), bevel=0.003)

table = (0.0, Y1 - 2.4, FLOOR)
common.box("table top", (table[0], table[1], FLOOR + 0.76), (2.8, 1.1, 0.05), cherry, bevel=0.01)
common.box("table apron", (table[0], table[1], FLOOR + 0.67), (2.6, 0.92, 0.13), cherry, bevel=0.004)
leg = common.lathe_mesh("table leg", [(0.045, 0.0), (0.04, 0.08), (0.055, 0.2), (0.03, 0.35), (0.05, 0.5),
                                      (0.035, 0.6), (0.045, 0.62), (0.045, 0.74), (0.0, 0.74)], 20)
for sx in (-1.2, 1.2):
    for sy in (-0.4, 0.4):
        common.instance(f"table leg {sx} {sy}", leg, (table[0] + sx, table[1] + sy, FLOOR), material_=cherry)
for sx in (-0.8, 0.8):
    common.candelabrum(candles, f"table candelabrum {sx}", (table[0] + sx, table[1] + 0.1, FLOOR + 0.785), brass,
                       arms=5, height=0.46, reach=0.18)

globe_at = (X1 - 2.6, Y1 - 2.2)
common.sphere("globe", (globe_at[0], globe_at[1], FLOOR + 1.0), 0.3, globe_material(), 64)
common.cylinder("globe ring", (globe_at[0], globe_at[1], FLOOR + 1.0), 0.36, 0.03, cherry, 48)
meridian = common.cylinder("meridian", (globe_at[0], globe_at[1], FLOOR + 1.0), 0.325, 0.012, brass, 64,
                           (r(90), r(23), 0))
stand = common.lathe_mesh("globe stand", [(0.0, 0.0), (0.28, 0.0), (0.28, 0.03), (0.06, 0.08), (0.04, 0.4),
                                          (0.07, 0.55), (0.04, 0.68), (0.0, 0.7)], 24)
common.instance("globe stand", stand, (globe_at[0], globe_at[1], FLOOR), material_=cherry)

# Rolling ladder on the right-hand cases, and its brass rail.
ladder_y = -0.6
rail_x = X1 - CASE_DEPTH - 0.08
common.cylinder("ladder rail", (rail_x, (Y0 + Y1) / 2, GROUND_TOP - 0.12), 0.015, Y1 - Y0 - 1.0, brass, 16,
                (r(90), 0, 0))
foot_x = X1 - 1.15
length = math.hypot(rail_x - foot_x, GROUND_TOP - 0.12 - FLOOR)
lean = math.atan2(rail_x - foot_x, GROUND_TOP - 0.12 - FLOOR)
mid = ((rail_x + foot_x) / 2, ladder_y, (GROUND_TOP - 0.12 + FLOOR) / 2)
for side in (-0.22, 0.22):
    # Built at the origin (box() bakes its position into the mesh), then leant about its own middle.
    o = common.box(f"ladder side {side}", (0, 0, 0), (0.035, 0.06, length), cherry, bevel=0.006)
    o.location = (mid[0], ladder_y + side, mid[2])
    o.rotation_euler = (0, lean, 0)
for k in range(1, 10):
    t = k / 10
    x = foot_x + (rail_x - foot_x) * t
    z = FLOOR + (GROUND_TOP - 0.12 - FLOOR) * t
    common.cylinder(f"rung {k}", (x, ladder_y, z), 0.016, 0.44, brass, 12, (r(90), 0, 0))

# The rug, centred under the room.
rug_w, rug_l = 4.2, 5.8
rug_centre = (0.0, 0.9)
rugb = common.MeshBuilder()
rugb.quad([(rug_centre[0] - rug_w / 2, rug_centre[1] - rug_l / 2, FLOOR + 0.012),
           (rug_centre[0] + rug_w / 2, rug_centre[1] - rug_l / 2, FLOOR + 0.012),
           (rug_centre[0] + rug_w / 2, rug_centre[1] + rug_l / 2, FLOOR + 0.012),
           (rug_centre[0] - rug_w / 2, rug_centre[1] + rug_l / 2, FLOOR + 0.012)])
rug = rugb.build("rug", rug_material(rug_w, rug_l))
rug.modifiers.new("thickness", "SOLIDIFY").thickness = 0.012

# ---------------------------------------------------------------------------------------------------------
# Sky and moonlight

moon_dir = Vector((-0.42, 0.38, 0.82)).normalized()
common.night_sky(scene, 1.0, moon=tuple(moon_dir))
common.sun_light("moonlight", aim(-moon_dir), 0.18, (0.62, 0.72, 1.0), 0.55)

print(f"{candles.count} candles")
common.render(scene, "library", samples=512, exposure=1.3, look="AgX - Base Contrast")
