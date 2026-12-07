"""A labelled room for checking the cube layers' orientation in the headset (not shipped)."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

scene = common.reset()
import bpy  # noqa: E402

r = math.radians
# Each wall its own colour and covered in labels, so any glance in the headset says which way is which and
# whether text reads mirrored.
walls = (
    ("front", (0, 4, 0), (8, 0.02, 8), (0.55, 0.18, 0.18), "FRONT ->", (r(90), 0, 0), lambda a, h: (a, 3.95, h)),
    ("right", (4, 0, 0), (0.02, 8, 8), (0.18, 0.5, 0.18), "RIGHT ->", (r(90), 0, r(-90)), lambda a, h: (3.95, -a, h)),
    ("back", (0, -4, 0), (8, 0.02, 8), (0.2, 0.28, 0.6), "BACK ->", (r(90), 0, r(180)), lambda a, h: (-a, -3.95, h)),
    ("left", (-4, 0, 0), (0.02, 8, 8), (0.55, 0.5, 0.15), "LEFT ->", (r(90), 0, r(90)), lambda a, h: (-3.95, a, h)),
)


def label(text, location, rotation, color, size=0.32):
    data = bpy.data.curves.new(text, "FONT")
    data.body = text
    data.align_x = "CENTER"
    data.align_y = "CENTER"
    data.size = size
    obj = bpy.data.objects.new(text, data)
    obj.location = location
    obj.rotation_euler = rotation
    obj.data.materials.append(common.emitter(text, color, 2.5))
    scene.collection.objects.link(obj)


for name, center, size, colour, text, rotation, place in walls:
    common.box(name, center, size, common.material(name, colour, 0.8))
    for across in (-2.6, -1.3, 0, 1.3, 2.6):
        for height in (-0.9, -0.3, 0.3, 0.9, 1.5, 2.1, 2.7):
            label(text, place(across, height), rotation, (1, 1, 1))
grey = common.material("grey", (0.45, 0.45, 0.45), 0.8)
common.box("floor", (0, 0, -1.25), (8, 8, 0.02), grey)
common.box("ceiling", (0, 0, 3), (8, 8, 0.02), grey)
for across in (-2, 0, 2):
    for along in (-2, 0, 2):
        label("UP: FRONT ^", (across, along, 2.95), (r(180), 0, r(180)), (1, 0.4, 1))
        label("DOWN: FRONT ^", (across, along, -1.2), (0, 0, 0), (0.3, 1, 1))
common.point_light("lamp", (0, 0, 2), 300)
common.render(scene, "test_pattern", width=4096, samples=64, preview_width=2048, preview_samples=32)
