"""A grand old cinema at night, lit by candles.

Thirteen rows of red velvet seats with walnut arms rise in steps away from a big screen, framed by red velvet
curtains under a gold-fringed valance. Walnut wainscot climbs the stepped side aisles, with dark gold damask above
and walnut pilasters carrying three-candle brass sconces. The ceiling is the Starry room's: the same fibre-optic
sky (every star and the Milky Way in the same place as seen from your seat), framed by a black velvet soffit
with a warm light hidden in it, washing down the walls. Amber
lights glow under the aisle steps, green EXIT signs stand out over the front doors, and the projection booth looks
out of the back wall.

The layout is the live cinema's (cpp/cinema.cpp; the screen is Cinema::kScreen*), so the theater's big screen
lands exactly on this one.

Rendered in three passes, in this order:
    ./render.sh cinema --stars          the sky alone, everything else a black cut-out, rendered exactly as the
                                        Starry room is (its look and exposure); kept in build/
    ./render.sh cinema                  the room by its own light, with the sky added: left.jpg, right.jpg
    ./render.sh cinema --screen-light   only the light a white screen throws into it: screen_left/right.jpg
The room and the screen's light are in linear light (the Standard view), so they add up on the headset: while a
picture plays on the big screen, it adds the screen's light, scaled to the picture's brightness. The sky has
its own pass because Starry's look crushes the dark tones the room lives in.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
from mathutils import Euler, Vector  # noqa: E402

import common  # noqa: E402

r = math.radians
rng = random.Random(7)
scene = common.reset()

# The Starry room's ceiling height, exposure and look (starry.py), so this sky can be its exact copy.
STARRY_CEILING, STARRY_EXPOSURE, STARRY_LOOK = 2.35, 0.6, "AgX - High Contrast"
SCREEN_LIGHT = "--screen-light" in sys.argv
STARS = "--stars" in sys.argv
EXPOSURE = 0.0 if SCREEN_LIGHT else STARRY_EXPOSURE if STARS else 1.6

# Layout: +y towards the screen, z up, the viewer's eyes at the origin in the middle of row 0.
FLOOR = -common.EYE_TO_FLOOR        # the viewer's row
ROW_DEPTH, RISER = 1.05, 0.36       # row to row; each row this much above the one in front: stadium seating
ROW_Y0 = -0.2                       # middle of the viewer's row
FIRST_ROW, LAST_ROW = -9, 3         # negative: in front of the viewer
SEATS_EACH_SIDE, SEAT_PITCH = 11, 0.62
BLOCK_HALF, HALF_W = 7.25, 9.0      # the seats; stepped aisles from there out to the walls
FRONT_WALL, BACK_WALL, CEILING = 12.85, -5.4, 5.6
SOFFIT, SOFFIT_DROP = 1.0, 0.67     # the black border round the stars, as Starry's (its drop scaled to this height)
SOFFIT_LOW = CEILING - SOFFIT_DROP
STAGE_FRONT, STAGE_HEIGHT = 12.1, 0.5
CURTAIN_INNER, VALANCE_BOTTOM, VALANCE_Y = 6.3, 3.8, FRONT_WALL - 0.5
SCREEN_W, SCREEN_H, SCREEN_Y, SCREEN_Z = 11.5, 7.2, 12.8, -0.25
SCONCE_Y = (10.2, 7.1, 4.0, 0.9, -2.2)
SCONCE_LIFT = 2.3                   # candle flames this far above the aisle floor
DOOR_Y = 11.45
BOOTH = ((0.5, 1.6), (3.7, 4.35))   # the projection booth's windows: |x| and z ranges
CANDLE = (1.0, 0.55, 0.26)


def row_y(row):
    return ROW_Y0 - row * ROW_DEPTH


def row_floor(row):
    return FLOOR + max(FIRST_ROW - 1, min(row, LAST_ROW)) * RISER


FRONT_FLOOR = row_floor(FIRST_ROW - 1)
BACK_FLOOR = row_floor(LAST_ROW)
STAGE_TOP = FRONT_FLOOR + STAGE_HEIGHT
FIRST_EDGE = row_y(FIRST_ROW) + ROW_DEPTH / 2   # the front of the first row
LAST_EDGE = row_y(LAST_ROW) - ROW_DEPTH / 2     # the back of the last row


def aisle_floor(y):
    """The side aisles' floor at y: two steps to each row, the front half of each a half riser lower."""
    step = math.floor((ROW_Y0 - y) / (ROW_DEPTH / 2) + 1)
    row = math.floor(step / 2)
    if row < FIRST_ROW:
        return row_floor(FIRST_ROW - 1)
    if row > LAST_ROW:
        return row_floor(LAST_ROW)
    return row_floor(row) - (RISER / 2 if step % 2 == 0 else 0.0)


def aim(direction):
    return Vector(direction).to_track_quat("-Z", "Y").to_euler()


def shown_at(level):
    """Emission strength that shows at `level` of white (the Standard view clips anything above 1)."""
    return level / 2 ** EXPOSURE


def house_light(location, power, colour, radius=0.05):
    """A light of the room's own: left out of the screen-light render."""
    return None if SCREEN_LIGHT else common.point_light("house light", location, power, colour, radius)


# ---------------------------------------------------------------------------------------------------------
# Materials


def coat(m, weight, roughness):
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Coat Weight"].default_value = weight
    bsdf.inputs["Coat Roughness"].default_value = roughness
    return m


def velvet(name, tint, scale=0.4, sheen=0.7):
    m = common.pbr(name, "velour_velvet", scale=scale, tint=tint, normal_strength=0.5)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Sheen Weight"].default_value = sheen
    bsdf.inputs["Sheen Roughness"].default_value = 0.35
    bsdf.inputs["Sheen Tint"].default_value = (1.0, 0.75, 0.75, 1)
    return m


def base_colour(m):
    bsdf = m.node_tree.nodes["Principled BSDF"]
    return bsdf, bsdf.inputs["Base Color"].links[0].from_socket


def seat_velvet():
    """Red velvet; each seat a shade different, the back sewn in three channels."""
    m = velvet("seat velvet", (0.85, 0.9, 0.7))
    tree = m.node_tree
    sh = common.Shader(tree)
    bsdf, colour = base_colour(m)
    position = sh.node("ShaderNodeTexCoord").outputs["Object"]
    x, _, z = sh.xyz(position)
    seam = sh.remap(sh.math("ABSOLUTE", sh.sub(sh.math("ABSOLUTE", x), 0.085)), 0.003, 0.008, 1.0, 0.0)
    seam = sh.mul(seam, sh.math("GREATER_THAN", z, 0.6))
    shade = sh.add(0.9, sh.mul(sh.node("ShaderNodeObjectInfo").outputs["Random"], 0.2))
    colour = sh.scale_colour(colour, sh.mul(shade, sh.sub(1.0, sh.mul(seam, 0.55))))
    sh.set(bsdf.inputs["Base Color"], colour)
    bump = sh.node("ShaderNodeBump", {"Strength": 0.5, "Distance": 0.004, "Height": sh.sub(1.0, seam)})
    sh.set(bump.inputs["Normal"], bsdf.inputs["Normal"].links[0].from_socket)
    sh.set(bsdf.inputs["Normal"], bump.outputs["Normal"])
    return m


def carpet_material():
    """Cinema carpet: deep burgundy with a gold diamond lattice and a small rosette in each diamond, woven
    texture from a wool set. The pattern lies flat on the treads and runs up the risers."""
    m = common.pbr("carpet", "wool_boucle", scale=0.3, normal_strength=0.6)
    tree = m.node_tree
    sh = common.Shader(tree)
    bsdf, fibre = base_colour(m)
    grain = sh.node("ShaderNodeRGBToBW", {"Color": fibre}).outputs[0]
    x, y, z = sh.xyz(sh.node("ShaderNodeTexCoord").outputs["Object"])
    _, _, nz = sh.xyz(sh.node("ShaderNodeNewGeometry").outputs["Normal"])
    flat = sh.math("GREATER_THAN", sh.math("ABSOLUTE", nz), 0.5)
    v = sh.add(sh.mul(y, flat), sh.mul(z, sh.sub(1.0, flat)))
    qx, qy = sh.mul(x, 2.0), sh.mul(v, 2.0)
    a = sh.math("ABSOLUTE", sh.sub(sh.math("FRACT", sh.add(qx, qy)), 0.5))
    b = sh.math("ABSOLUTE", sh.sub(sh.math("FRACT", sh.sub(qx, qy)), 0.5))
    lines = sh.math("LESS_THAN", sh.math("MINIMUM", a, b), 0.028)
    centre = sh.vec("LENGTH", sh.combine(sh.sub(0.5, a), sh.sub(0.5, b), 0.0))
    dot = sh.math("LESS_THAN", centre, 0.06)
    ring = sh.math("LESS_THAN", sh.math("ABSOLUTE", sh.sub(centre, 0.15)), 0.016)
    motif = sh.math("MAXIMUM", lines, sh.math("MAXIMUM", dot, ring))
    pattern = sh.mix(motif, (0.07, 0.011, 0.015), (0.26, 0.15, 0.05))
    sh.set(bsdf.inputs["Base Color"], sh.scale_colour(pattern, sh.add(0.55, sh.mul(grain, 2.8))))
    bsdf.inputs["Sheen Weight"].default_value = 0.5
    bsdf.inputs["Sheen Roughness"].default_value = 0.5
    return m


def damask_material():
    """Dark gold damask on the walls: the jacquard's quatrefoil weave, recoloured."""
    m = common.pbr("damask", "quatrefoil_jacquard_fabric", scale=0.55, normal_strength=0.8)
    tree = m.node_tree
    sh = common.Shader(tree)
    bsdf, colour = base_colour(m)
    weave = sh.node("ShaderNodeRGBToBW", {"Color": colour}).outputs[0]
    sh.set(bsdf.inputs["Base Color"], sh.scale_colour(sh.combine(0.11, 0.066, 0.034),
                                                      sh.math("POWER", sh.div(weave, 0.063), 1.3)))
    bsdf.inputs["Sheen Weight"].default_value = 0.4
    return m


def screen_material():
    if not SCREEN_LIGHT:   # a matte white screen, lit only by the room
        return common.material("screen", (0.45, 0.45, 0.45), 0.95)
    # A white screen giving out light from its front only (display white: 1 at this render's exposure).
    m = bpy.data.materials.new("screen light")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    front = sh.sub(1.0, sh.node("ShaderNodeNewGeometry").outputs["Backfacing"])
    emission = sh.node("ShaderNodeEmission", {"Color": (1.0, 1.0, 1.0), "Strength": sh.mul(front, shown_at(1.0))})
    sh.output(emission.outputs[0])
    m.cycles.emission_sampling = "FRONT"
    return m


carpet = carpet_material()
seat_red = seat_velvet()
curtain_red = velvet("curtain velvet", (0.95, 0.8, 0.6), scale=0.6, sheen=0.9)
black_velvet = velvet("masking", (0.03, 0.4, 0.2), scale=0.6, sheen=0.4)
damask = damask_material()
walnut = coat(common.pbr("walnut", "dark_wood", scale=1.2, tint=(0.6, 1.2, 1.6), roughness_scale=0.7,
                         normal_strength=0.4), 0.45, 0.1)
stage_wood = coat(common.pbr("stage", "flamed_black_veneer", scale=1.8, tint=(0.35, 0.3, 0.28),
                             roughness_scale=0.6, normal_strength=0.3), 0.5, 0.12)
leather = common.pbr("door leather", "leather_red_03", scale=0.5, tint=(0.9, 0.9, 0.9), normal_strength=0.8)
lacquer = coat(common.material("lacquer", (0.014, 0.012, 0.012), 0.3), 0.6, 0.1)
plaster = common.material("booth", (0.03, 0.03, 0.034), 0.8)
grille = common.material("grille", (0.012, 0.012, 0.013), 0.9, Sheen_Weight=0.3)
brass = common.metal("brass", (0.8, 0.6, 0.32), 0.26)
gilt = common.metal("gilt", (0.88, 0.66, 0.3), 0.24)
led = common.emitter("step light", (1.0, 0.5, 0.16), 0.0 if SCREEN_LIGHT else shown_at(0.9))
exit_green = common.emitter("exit", (0.12, 1.0, 0.4), 0.0 if SCREEN_LIGHT else shown_at(0.85))
lens = common.emitter("lens", (1.0, 0.96, 0.88), shown_at(1.0) if SCREEN_LIGHT else shown_at(0.08))
# Starry's sky: its fibres and spacing grown with the height, so each star is where it is there, as seen from
# the seat. It shines only in its own pass; elsewhere the panel is its black fabric.
stars = common.star_ceiling("stars", scale=CEILING / STARRY_CEILING, strength=1.0 if STARS else 0.0)
matte_black = common.material("matte black", (0.01, 0.01, 0.01), 0.85)
candles = common.Candles(CANDLE, power=8.0, flame_strength=30.0, glow_strength=1.0, lit=not SCREEN_LIGHT)

# ---------------------------------------------------------------------------------------------------------
# Floor: stadium rows, stepped side aisles with a light under each step's nose, flat ends front and back

floor = common.MeshBuilder()
lights = common.MeshBuilder()
bottom = FRONT_FLOOR - 0.3
for row in range(FIRST_ROW, LAST_ROW + 1):
    yc, f = row_y(row), row_floor(row)
    back, front = yc - ROW_DEPTH / 2, yc + ROW_DEPTH / 2
    floor.box((-BLOCK_HALF, back, bottom), (BLOCK_HALF, front, f))
    for side in (-1, 1):
        xa, xb = sorted((side * BLOCK_HALF, side * HALF_W))
        floor.box((xa, yc, bottom), (xb, front, f - RISER / 2))
        floor.box((xa, back, bottom), (xb, yc, f))
        for nose, top in ((front, f - RISER / 2), (yc, f)):
            if row == FIRST_ROW and nose == front:
                continue
            lights.box((xa + 0.08, nose, top - 0.032), (xb - 0.08, nose + 0.004, top - 0.014))
floor.box((-HALF_W, FIRST_EDGE, bottom), (HALF_W, STAGE_FRONT, FRONT_FLOOR))
floor.box((-HALF_W, BACK_WALL, bottom), (HALF_W, LAST_EDGE, BACK_FLOOR))
floor.build("floor", carpet)
lights.build("step lights", led)

# ---------------------------------------------------------------------------------------------------------
# Seats: one velvet seat, one standard with its walnut arm, one end panel, placed row by row


def built(name, size, material_, bevel, location, rotation=(0, 0, 0), segments=4):
    """A rounded box built at the origin and then placed (box() bakes its position into the mesh)."""
    o = common.box(name, (0, 0, 0), size, material_, bevel=bevel, segments=segments)
    o.location = location
    o.rotation_euler = rotation
    return o


tilt = 0.17   # seat backs lean back this much
back_centre = Vector((0, -0.30, 0.82))
shell_offset = Vector((0, -0.095, 0))   # the walnut shell on the back's rear face, leaning with it
shell_offset.rotate(Euler((tilt, 0, 0)))
seat = common.merged_mesh("seat", [
    built("cushion", (0.5, 0.5, 0.15), seat_red, 0.06, (0, 0.03, 0.43)),
    built("back", (0.5, 0.17, 0.74), seat_red, 0.07, tuple(back_centre), (tilt, 0, 0)),
    built("shell", (0.47, 0.03, 0.68), walnut, 0.012, tuple(back_centre + shell_offset), (tilt, 0, 0), 2),
])
arm = common.merged_mesh("arm", [
    built("standard", (0.07, 0.48, 0.62), lacquer, 0.02, (0, -0.03, 0.31), segments=2),
    built("armrest", (0.1, 0.58, 0.07), walnut, 0.03, (0, -0.02, 0.665)),
])
plaque = common.cylinder("plaque", (0, 0, 0), 0.045, 0.006, brass, 24)
plaque.location = (0.043, 0.02, 0.5)
plaque.rotation_euler = (0, r(90), 0)
end_panel = common.merged_mesh("row end", [built("end", (0.08, 0.68, 0.74), walnut, 0.035, (0, -0.04, 0.37)),
                                           plaque])
for row in range(FIRST_ROW, LAST_ROW + 1):
    yc, f = row_y(row), row_floor(row)
    for k in range(-SEATS_EACH_SIDE, SEATS_EACH_SIDE + 1):
        if row == 0 and k == 0:
            continue   # the viewer's own seat (its arms stay)
        common.instance(f"seat {row} {k}", seat, (k * SEAT_PITCH, yc, f))
    for k in range(-SEATS_EACH_SIDE + 1, SEATS_EACH_SIDE + 1):
        common.instance(f"arm {row} {k}", arm, ((k - 0.5) * SEAT_PITCH, yc, f))
    end_x = (SEATS_EACH_SIDE + 0.5) * SEAT_PITCH + 0.02
    common.instance(f"row end {row} r", end_panel, (end_x, yc, f))
    common.instance(f"row end {row} l", end_panel, (-end_x, yc, f), scale=(-1, 1, 1))

# ---------------------------------------------------------------------------------------------------------
# Walls: wainscot stepping up with the aisle, damask above, walnut pilasters with the sconces

segments = [(FIRST_EDGE, FRONT_WALL, FRONT_FLOOR)]
for row in range(FIRST_ROW, LAST_ROW + 1):
    yc, f = row_y(row), row_floor(row)
    segments += [(yc, yc + ROW_DEPTH / 2, f - RISER / 2), (yc - ROW_DEPTH / 2, yc, f)]
segments.append((BACK_WALL, LAST_EDGE, BACK_FLOOR))

wood = common.MeshBuilder()
cloth = common.MeshBuilder()
for side in (-1, 1):
    def span(inner, outer=HALF_W + 0.1):
        return sorted((side * inner, side * outer))

    for y0, y1, f in segments:
        top = f + 1.0
        x0, x1 = span(HALF_W - 0.02)
        wood.box((x0, y0, f), (x1, y1, top))
        panels = max(1, round((y1 - y0) / 0.6))
        for i in range(panels):                              # raised panels
            a = y0 + (y1 - y0) * i / panels + 0.05
            b = y0 + (y1 - y0) * (i + 1) / panels - 0.05
            x0, x1 = span(HALF_W - 0.032)
            wood.box((x0, a, f + 0.13), (x1, b, top - 0.12))
        x0, x1 = span(HALF_W - 0.07)
        wood.box((x0, y0, top), (x1, y1, top + 0.06))        # cap rail
        x0, x1 = span(HALF_W - 0.005)
        cloth.box((x0, y0, top + 0.06), (x1, y1, SOFFIT_LOW))
    for y in SCONCE_Y:                                       # pilasters, up to the soffit
        f = aisle_floor(y) + 1.06
        x0, x1 = span(HALF_W - 0.1)
        wood.box((x0, y - 0.18, f), (x1, y + 0.18, SOFFIT_LOW))
        x0, x1 = span(HALF_W - 0.13)
        wood.box((x0, y - 0.22, f), (x1, y + 0.22, f + 0.18))                      # base
        wood.box((x0, y - 0.22, SOFFIT_LOW - 0.23), (x1, y + 0.22, SOFFIT_LOW - 0.09))   # capital
        x0, x1 = span(HALF_W - 0.11)
        wood.box((x0, y - 0.12, f + 0.3), (x1, y + 0.12, SOFFIT_LOW - 0.37))       # sunk panel's surround

# Back wall: wainscot, damask with the booth's windows cut out of it.
y_back = BACK_WALL
wood.box((-HALF_W, y_back - 0.1, BACK_FLOOR), (HALF_W, y_back + 0.02, BACK_FLOOR + 1.0))
wood.box((-HALF_W, y_back - 0.1, BACK_FLOOR + 1.0), (HALF_W, y_back + 0.07, BACK_FLOOR + 1.06))
(wx0, wx1), (wz0, wz1) = BOOTH
for lo, hi in (((-HALF_W, BACK_FLOOR + 1.06), (HALF_W, wz0)), ((-HALF_W, wz1), (HALF_W, SOFFIT_LOW)),
               ((-wx0, wz0), (wx0, wz1)), ((-HALF_W, wz0), (-wx1, wz1)), ((wx1, wz0), (HALF_W, wz1))):
    cloth.box((lo[0], y_back - 0.1, lo[1]), (hi[0], y_back + 0.005, hi[1]))
for side in (-1, 1):                                          # window frames
    xa, xb = sorted((side * wx0, side * wx1))
    for lo, hi in (((xa - 0.05, wz0 - 0.06), (xb + 0.05, wz0)), ((xa - 0.05, wz1), (xb + 0.05, wz1 + 0.06)),
                   ((xa - 0.05, wz0), (xa, wz1)), ((xb, wz0), (xb + 0.05, wz1))):
        wood.box((lo[0], y_back - 0.1, lo[1]), (hi[0], y_back + 0.04, hi[1]))
common.bevel(wood.build("woodwork", walnut), 0.004)
cloth.build("damask", damask)

# The projection booth behind: a dim room, a projector at each window, its lens lit while a film plays.
booth = common.MeshBuilder()
for lo, hi in (((-2.2, -6.8, 3.3), (2.2, -6.7, 4.8)), ((-2.2, -6.8, 3.2), (2.2, y_back - 0.1, 3.3)),
               ((-2.2, -6.8, 4.8), (2.2, y_back - 0.1, 4.9)), ((-2.3, -6.8, 3.2), (-2.2, y_back - 0.1, 4.9)),
               ((2.2, -6.8, 3.2), (2.3, y_back - 0.1, 4.9))):
    booth.box(lo, hi)
booth.build("booth", plaster)
for side in (-1, 1):
    x = side * (wx0 + wx1) / 2
    common.box(f"projector {side}", (x, -6.15, 3.85), (0.42, 0.75, 0.42), lacquer, bevel=0.03)
    common.cylinder(f"lens barrel {side}", (x, -5.72, 3.92), 0.075, 0.12, lacquer, 32, (r(90), 0, 0))
    common.cylinder(f"lens {side}", (x, -5.655, 3.92), 0.055, 0.004, lens, 32, (r(90), 0, 0))
house_light((0, -6.3, 4.6), 4.0, (0.55, 0.65, 1.0), 0.2)

# Ceiling: the Starry room's. A star panel (its origin at 0, so the sky's coordinates are the room's, in
# metres), sunk in a black velvet soffit that runs round the walls and meets the valance at the front, with
# a black lip at its inner edge and a warm strip hidden in it, grazing down the walls.
front = VALANCE_Y - 0.07                                      # the valance's face
inner = (-HALF_W + SOFFIT, HALF_W - SOFFIT, BACK_WALL + SOFFIT, front - SOFFIT)
common.mesh_object("star panel", [(inner[0], inner[2], CEILING), (inner[1], inner[2], CEILING),
                                  (inner[1], inner[3], CEILING), (inner[0], inner[3], CEILING)],
                   [(3, 2, 1, 0)], stars)
width, depth = 2 * HALF_W, front - BACK_WALL
cy = (BACK_WALL + front) / 2
for name, center, size in (
        ("soffit left", (-HALF_W + SOFFIT / 2, cy, SOFFIT_LOW + 0.02), (SOFFIT, depth, 0.04)),
        ("soffit right", (HALF_W - SOFFIT / 2, cy, SOFFIT_LOW + 0.02), (SOFFIT, depth, 0.04)),
        ("soffit back", (0, BACK_WALL + SOFFIT / 2, SOFFIT_LOW + 0.02), (width - 2 * SOFFIT, SOFFIT, 0.04)),
        ("soffit front", (0, front - SOFFIT / 2, SOFFIT_LOW + 0.02), (width - 2 * SOFFIT, SOFFIT, 0.04))):
    common.box(name, center, size, black_velvet)
icx, icy = (inner[0] + inner[1]) / 2, (inner[2] + inner[3]) / 2
for name, center, size in (
        ("lip left", (inner[0], icy, SOFFIT_LOW + SOFFIT_DROP / 2), (0.02, inner[3] - inner[2], SOFFIT_DROP)),
        ("lip right", (inner[1], icy, SOFFIT_LOW + SOFFIT_DROP / 2), (0.02, inner[3] - inner[2], SOFFIT_DROP)),
        ("lip back", (icx, inner[2], SOFFIT_LOW + SOFFIT_DROP / 2), (inner[1] - inner[0], 0.02, SOFFIT_DROP)),
        ("lip front", (icx, inner[3], SOFFIT_LOW + SOFFIT_DROP / 2), (inner[1] - inner[0], 0.02, SOFFIT_DROP))):
    common.box(name, center, size, matte_black)
common.box("ceiling cap", (0, cy, CEILING + 0.06), (width, depth, 0.02), matte_black)
if not SCREEN_LIGHT:              # the wash, Starry's colour (not over the valance: it would streak the screen)
    for name, location, size, power in (
            ("wash left", (-HALF_W + 0.25, cy, SOFFIT_LOW - 0.01), (0.03, depth - 1.0), 5.0),
            ("wash right", (HALF_W - 0.25, cy, SOFFIT_LOW - 0.01), (0.03, depth - 1.0), 5.0),
            ("wash back", (0, BACK_WALL + 0.25, SOFFIT_LOW - 0.01), (width - 1.0, 0.03), 4.0)):
        light = common.area_light(name, location, (0, 0, 0), size, power, (1.0, 0.8, 0.64))
        light.data.spread = r(70)

# ---------------------------------------------------------------------------------------------------------
# The front: stage, black masking, the screen, curtains and valance


stage = common.MeshBuilder()
stage.box((-HALF_W, STAGE_FRONT, bottom), (HALF_W, FRONT_WALL, STAGE_TOP))
common.bevel(stage.build("stage", stage_wood), 0.006)
common.box("stage fascia", (0, STAGE_FRONT - 0.01, (FRONT_FLOOR + STAGE_TOP - 0.04) / 2),
           (2 * HALF_W, 0.02, STAGE_TOP - 0.04 - FRONT_FLOOR), black_velvet)
common.box("stage nosing", (0, STAGE_FRONT, STAGE_TOP - 0.015), (2 * HALF_W, 0.05, 0.04), gilt, bevel=0.01)
common.box("masking", (0, FRONT_WALL + 0.05, (STAGE_TOP + CEILING) / 2), (2 * HALF_W, 0.1, CEILING - STAGE_TOP),
           black_velvet)
sx, sz0, sz1 = SCREEN_W / 2, SCREEN_Z - SCREEN_H / 2, SCREEN_Z + SCREEN_H / 2
screen = common.mesh_object("screen", [(-sx, SCREEN_Y, sz0), (sx, SCREEN_Y, sz0), (sx, SCREEN_Y, sz1),
                                       (-sx, SCREEN_Y, sz1)], [(0, 1, 2, 3)], screen_material())
if SCREEN_LIGHT:
    screen.visible_camera = False   # the picture itself is drawn there


def pleated(name, x0, x1, z0, z1, y, depth, period, material_, rows=24):
    """Velvet hung in folds: a sheet rippled in y by two mixed frequencies, the folds a little deeper towards
    the hem, so it looks hung, not stamped."""
    k = 2 * math.pi / period
    columns = max(2, math.ceil(abs(x1 - x0) / period * 12))
    vertices, faces = [], []
    for j in range(rows + 1):
        t = j / rows
        z = z0 + (z1 - z0) * t
        for i in range(columns + 1):
            x = x0 + (x1 - x0) * i / columns
            fold = math.sin(k * x + 0.25 * t) + 0.35 * math.sin(1.87 * k * x + 1.3 - 0.4 * t)
            vertices.append((x, y + depth * (1.25 - 0.35 * t) * fold, z))
    for j in range(rows):
        for i in range(columns):
            a = j * (columns + 1) + i
            faces.append((a, a + 1, a + columns + 2, a + columns + 1))
    obj = common.mesh_object(name, vertices, faces, material_, smooth=True)
    obj.modifiers.new("thickness", "SOLIDIFY").thickness = 0.012
    return obj


for side in (-1, 1):
    pleated(f"curtain {side}", side * CURTAIN_INNER, side * HALF_W, STAGE_TOP, VALANCE_BOTTOM + 0.3,
            FRONT_WALL - 0.3, 0.07, 0.24, curtain_red)
pleated("valance", -HALF_W, HALF_W, VALANCE_BOTTOM, CEILING, VALANCE_Y, 0.05, 0.32, curtain_red, 12)
common.box("valance trim", (0, FRONT_WALL - 0.59, VALANCE_BOTTOM + 0.03), (2 * HALF_W, 0.04, 0.07), gilt,
           bevel=0.012)
fringe = common.MeshBuilder()
x = -HALF_W + 0.01
while x < HALF_W:
    drop = 0.12 + 0.015 * math.sin(x * 9.0)
    fringe.box((x - 0.003, FRONT_WALL - 0.6, VALANCE_BOTTOM - drop), (x + 0.003, FRONT_WALL - 0.594,
                                                                       VALANCE_BOTTOM + 0.005))
    x += 0.022
fringe.build("fringe", gilt)

# Footlights at the stage's edge, hidden, washing the curtains upwards.
if not SCREEN_LIGHT:
    for side in (-1, 1):
        common.spot_light(f"footlight {side}", (side * 7.65, STAGE_FRONT + 0.05, STAGE_TOP + 0.05),
                          aim((side * 0.15, 0.3, 1)), 45.0, (1.0, 0.6, 0.35), 120, 1.0, 0.15)

# ---------------------------------------------------------------------------------------------------------
# Doors at the front of each side wall, EXIT signs over them, surround speakers, candle sconces

for side in (-1, 1):
    wall = side * HALF_W
    inward = -side
    frame = common.MeshBuilder()
    for lo, hi in (((DOOR_Y - 0.69, FRONT_FLOOR), (DOOR_Y - 0.6, FRONT_FLOOR + 2.29)),
                   ((DOOR_Y + 0.6, FRONT_FLOOR), (DOOR_Y + 0.69, FRONT_FLOOR + 2.29)),
                   ((DOOR_Y - 0.69, FRONT_FLOOR + 2.2), (DOOR_Y + 0.69, FRONT_FLOOR + 2.29))):
        x0, x1 = sorted((wall, wall + inward * 0.06))
        frame.box((x0, lo[0], lo[1]), (x1, hi[0], hi[1]))
    common.bevel(frame.build(f"door frame {side}", walnut), 0.006)
    for leaf in (-1, 1):
        y = DOOR_Y + leaf * 0.3
        x = wall + inward * 0.035
        common.box(f"door {side} {leaf}", (x, y, FRONT_FLOOR + 1.1), (0.05, 0.585, 2.18), leather, bevel=0.02)
        common.box(f"push plate {side} {leaf}", (x + inward * 0.027, y - leaf * 0.18, FRONT_FLOOR + 1.15),
                   (0.004, 0.1, 0.32), brass, bevel=0.002)
    sign_x = wall + inward * 0.33
    common.box(f"exit bracket {side}", (wall + inward * 0.02, DOOR_Y, FRONT_FLOOR + 2.55), (0.04, 0.04, 0.08),
               brass)
    common.box(f"exit sign {side}", (sign_x, DOOR_Y, FRONT_FLOOR + 2.55), (0.6, 0.07, 0.22), lacquer, bevel=0.01)
    text = bpy.data.curves.new(f"exit {side}", "FONT")
    text.body = "EXIT"
    text.size = 0.15
    text.align_x, text.align_y = "CENTER", "CENTER"
    text.extrude = 0.001
    text.materials.append(exit_green)
    letters = bpy.data.objects.new(f"exit {side}", text)
    letters.location = (sign_x, DOOR_Y - 0.037, FRONT_FLOOR + 2.55)
    letters.rotation_euler = (r(90), 0, 0)
    scene.collection.objects.link(letters)

    for k in range(len(SCONCE_Y)):
        y = SCONCE_Y[k] - 1.55
        common.box(f"speaker {side} {k}", (wall + inward * 0.13, y, aisle_floor(y) + 3.45), (0.24, 0.36, 0.54),
                   grille, bevel=0.02)
    for k, y in enumerate(SCONCE_Y):
        common.candle_sconce(candles, f"sconce {side} {k}", (wall + inward * 0.1, y,
                                                             aisle_floor(y) + SCONCE_LIFT - 0.25), side * r(90), brass)

world = bpy.data.worlds.new("world")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)
scene.world = world

print(f"{candles.count} candles")
if STARS:
    # Nothing but the sky: every other surface cuts it out in black, and nothing else gives light.
    cut_out = bpy.data.materials.new("cut out")
    cut_out.use_nodes = True
    nodes = cut_out.node_tree.nodes
    nodes.clear()
    holdout = nodes.new("ShaderNodeHoldout")
    cut_out.node_tree.links.new(holdout.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    for obj in list(scene.objects):
        if obj.type == "LIGHT":
            bpy.data.objects.remove(obj)
        elif obj.name != "star panel" and hasattr(obj.data, "materials"):
            if not obj.material_slots:
                obj.data.materials.append(cut_out)
            for slot in obj.material_slots:
                slot.material = cut_out
    common.render(scene, "cinema", samples=512, exposure=EXPOSURE, look=STARRY_LOOK, prefix="stars_", atlas=False)
elif SCREEN_LIGHT:
    common.render(scene, "cinema", samples=512, exposure=EXPOSURE, view="Standard", prefix="screen_")
else:
    common.render(scene, "cinema", samples=512, exposure=EXPOSURE, view="Standard", add="cinema_stars")
