"""A black screening room under a fibre-optic star ceiling.

Black velvet acoustic panels, a polished black wood floor that mirrors the stars, a thin warm line of light
along the foot of each wall and a soft wash down the panels from the ceiling's edge; everything else is the
stars: three sizes of fibre, each with its own spread of colour temperature, and a faint Milky Way of fine
fibres across the middle.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import common  # noqa: E402

FLOOR = -common.EYE_TO_FLOOR
CEILING = 2.35                     # star panel, above the eyes (room 3.6 m high)
LEFT, RIGHT, BACK, FRONT = -4.0, 4.0, -4.5, 5.5
SOFFIT = 0.45                      # the dropped border around the star panel
SOFFIT_DROP = 0.28
PANEL_TOP = CEILING - SOFFIT_DROP - 0.06
SKIRT = 0.16                       # black plinth along the foot of the walls, LED line above it

scene = common.reset()
r = math.radians


# ---------------------------------------------------------------------------------------------------------
# Materials

velvet = common.pbr("velvet", "velour_velvet", scale=0.6, tint=(0.05, 0.045, 0.05), roughness_scale=1.0,
                    normal_strength=0.6)
bsdf = velvet.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Sheen Weight"].default_value = 0.6
bsdf.inputs["Sheen Roughness"].default_value = 0.35
bsdf.inputs["Sheen Tint"].default_value = (0.55, 0.5, 0.55, 1)

floor_mat = common.pbr("floor", "flamed_black_veneer", scale=2.2, tint=(0.32, 0.3, 0.3), roughness_scale=0.35,
                       normal_strength=0.25)
floor_bsdf = floor_mat.node_tree.nodes["Principled BSDF"]
floor_bsdf.inputs["Coat Weight"].default_value = 0.8
floor_bsdf.inputs["Coat Roughness"].default_value = 0.04

lacquer = common.material("lacquer", (0.012, 0.012, 0.012), 0.18, Coat_Weight=0.6, Coat_Roughness=0.08)
matte_black = common.material("matte black", (0.01, 0.01, 0.01), 0.85)
warm_led = common.emitter("warm led", (1.0, 0.58, 0.28), 1.3)


# ---------------------------------------------------------------------------------------------------------
# Room

width, depth = RIGHT - LEFT, FRONT - BACK
cx, cy = (LEFT + RIGHT) / 2, (BACK + FRONT) / 2
common.box("floor", (cx, cy, FLOOR - 0.05), (width + 0.4, depth + 0.4, 0.1), floor_mat)

# Star panel (the object's origin stays at 0 so its coordinates are the room's, in metres).
inner = (LEFT + SOFFIT, RIGHT - SOFFIT, BACK + SOFFIT, FRONT - SOFFIT)
common.mesh_object("star panel", [(inner[0], inner[2], CEILING), (inner[1], inner[2], CEILING),
                                  (inner[1], inner[3], CEILING), (inner[0], inner[3], CEILING)],
                   [(3, 2, 1, 0)], common.star_ceiling())

# Soffit: the border, a step down from the star panel, with its inner face lit softly from inside.
low = CEILING - SOFFIT_DROP
for name, center, size in (
        ("soffit left", (LEFT + SOFFIT / 2, cy, low + 0.02), (SOFFIT, depth, 0.04)),
        ("soffit right", (RIGHT - SOFFIT / 2, cy, low + 0.02), (SOFFIT, depth, 0.04)),
        ("soffit back", (cx, BACK + SOFFIT / 2, low + 0.02), (width - 2 * SOFFIT, SOFFIT, 0.04)),
        ("soffit front", (cx, FRONT - SOFFIT / 2, low + 0.02), (width - 2 * SOFFIT, SOFFIT, 0.04))):
    common.box(name, center, size, velvet)
for name, center, size in (
        ("lip left", (inner[0], cy, low + SOFFIT_DROP / 2), (0.02, depth - 2 * SOFFIT, SOFFIT_DROP)),
        ("lip right", (inner[1], cy, low + SOFFIT_DROP / 2), (0.02, depth - 2 * SOFFIT, SOFFIT_DROP)),
        ("lip back", (cx, inner[2], low + SOFFIT_DROP / 2), (width - 2 * SOFFIT, 0.02, SOFFIT_DROP)),
        ("lip front", (cx, inner[3], low + SOFFIT_DROP / 2), (width - 2 * SOFFIT, 0.02, SOFFIT_DROP))):
    common.box(name, center, size, matte_black)
common.box("ceiling cap", (cx, cy, CEILING + 0.06), (width, depth, 0.02), matte_black)

# Walls: a black shell, then velvet acoustic panels in a grid of tall bays.
for name, center, size in (("wall left", (LEFT - 0.05, cy, 0.5), (0.1, depth, 4)),
                           ("wall right", (RIGHT + 0.05, cy, 0.5), (0.1, depth, 4)),
                           ("wall back", (cx, BACK - 0.05, 0.5), (width, 0.1, 4)),
                           ("wall front", (cx, FRONT + 0.05, 0.5), (width, 0.1, 4))):
    common.box(name, center, size, matte_black)

PANEL_BOTTOM = FLOOR + SKIRT + 0.05
panel_height = PANEL_TOP - PANEL_BOTTOM


def panels(start, end, fixed, axis, inward):
    """A row of panels along one wall. axis 'x': the wall runs along x at y = fixed; 'y': along y at x = fixed."""
    length = end - start
    count = max(1, round(length / 1.15))
    step = length / count
    gap = 0.018
    for i in range(count):
        middle = start + step * (i + 0.5)
        thickness = 0.05
        offset = fixed + inward * thickness / 2
        if axis == "x":
            center, size = (middle, offset, PANEL_BOTTOM + panel_height / 2), (step - gap, thickness, panel_height)
        else:
            center, size = (offset, middle, PANEL_BOTTOM + panel_height / 2), (thickness, step - gap, panel_height)
        common.box(f"panel {axis}{fixed:.1f} {i}", center, size, velvet, bevel=0.012, segments=4)


panels(BACK, FRONT, LEFT, "y", +1)
panels(BACK, FRONT, RIGHT, "y", -1)
panels(LEFT, RIGHT, BACK, "x", +1)
panels(LEFT, RIGHT, FRONT, "x", -1)

# Plinth with a warm LED line on top of it, set back, washing the floor and the foot of the panels.
for name, center, size, led_center, led_size in (
        ("skirt left", (LEFT + 0.06, cy, FLOOR + SKIRT / 2), (0.12, depth, SKIRT),
         (LEFT + 0.125, cy, FLOOR + SKIRT + 0.008), (0.012, depth - 0.3, 0.008)),
        ("skirt right", (RIGHT - 0.06, cy, FLOOR + SKIRT / 2), (0.12, depth, SKIRT),
         (RIGHT - 0.125, cy, FLOOR + SKIRT + 0.008), (0.012, depth - 0.3, 0.008)),
        ("skirt back", (cx, BACK + 0.06, FLOOR + SKIRT / 2), (width, 0.12, SKIRT),
         (cx, BACK + 0.125, FLOOR + SKIRT + 0.008), (width - 0.3, 0.012, 0.008)),
        ("skirt front", (cx, FRONT - 0.06, FLOOR + SKIRT / 2), (width, 0.12, SKIRT),
         (cx, FRONT - 0.125, FLOOR + SKIRT + 0.008), (width - 0.3, 0.012, 0.008))):
    common.box(name, center, size, lacquer, bevel=0.004)
    common.box(name + " led", led_center, led_size, warm_led)

# Wall wash: hidden strips in the soffit, grazing down the panels.
for name, location, size in (("wash left", (LEFT + 0.16, cy, low - 0.01), (0.03, depth - 1.0)),
                             ("wash right", (RIGHT - 0.16, cy, low - 0.01), (0.03, depth - 1.0)),
                             ("wash back", (cx, BACK + 0.16, low - 0.01), (width - 1.0, 0.03)),
                             ("wash front", (cx, FRONT - 0.16, low - 0.01), (width - 1.0, 0.03))):
    light = common.area_light(name, location, (0, 0, 0), size, 18.0, (1.0, 0.8, 0.64))
    light.data.spread = r(70)

world = bpy.data.worlds.new("world")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)
scene.world = world

common.render(scene, "starry", samples=512, exposure=0.6, look="AgX - High Contrast")
