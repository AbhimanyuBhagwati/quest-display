"""The words on screen: titles, captions and the end card, as transparent PNGs, one set per cut.

    blender -b --factory-startup -P cards.py -- [--name "Your Name"] [--clip]

→ build/cards/<cut>/<card>.png at that cut's size (wide: 1920 × 1080, feed: 1080 × 1350). edit.py lays them over
the shots and fades them. Set in Inter (the typeface Blender ships, SIL Open Font License), drawn flat by
Workbench so the edges are clean.

The end card's numbers are only measured ones (README.md, docs/PERFORMANCE.md). --name adds a line for your
name under them; --clip moves the end card's words aside to leave room for a clip from the headset.
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shots  # noqa: E402
import stage  # noqa: E402
from stage import common  # noqa: E402

FONT = os.path.join(os.path.dirname(bpy.app.binary_path), "..", "Resources", bpy.app.version_string[:3],
                    "datafiles", "fonts", "Inter.woff2")
WHITE = (1.0, 0.965, 0.92)
DIM = (0.86, 0.84, 0.8)
GOLD = (0.98, 0.78, 0.5)


def linear(c):
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def text(body, x, y, size, colour=WHITE, align="CENTER", tracking=0.0, caps=False):
    """`body` with its centre line at pixel (x, y) from the top left."""
    curve = bpy.data.curves.new(body, "FONT")
    curve.body = body.upper() if caps else body
    curve.font = bpy.data.fonts.load(FONT, check_existing=True)
    curve.size = size
    curve.space_character = 1 + tracking
    curve.align_x = align
    curve.align_y = "CENTER"
    m = bpy.data.materials.new(body)
    m.diffuse_color = (*linear(colour), 1)
    curve.materials.append(m)
    obj = bpy.data.objects.new(body, curve)
    obj.location = (x, -y, 0)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def rule(x, y, length, colour=DIM, thickness=1.5):
    """A hairline from (x, y), `length` px long (negative: leftwards)."""
    bpy.ops.mesh.primitive_plane_add(size=1, location=(x + length / 2, -y, 0))
    obj = bpy.context.object
    obj.scale = (abs(length), thickness, 1)
    m = bpy.data.materials.new("rule")
    m.diffuse_color = (*linear(colour), 1)
    obj.data.materials.append(m)
    return obj


def caption(cut, words, w, h):
    """A tracked caption: bottom left on the wide cut, bottom centre on the feed (sized for a phone)."""
    if cut == "wide":
        rule(96, h - 104, 48)
        text(words, 164, h - 104, 36, WHITE, "LEFT", 0.3, caps=True)
    else:
        text(words, w / 2, h - 130, 44, WHITE, "CENTER", 0.3, caps=True)


def subtitle(cut, lines, w, h):
    """One or two lines of explanation along the bottom (the feed's split in two)."""
    if cut == "wide":
        text(" ".join(lines), w / 2, h - 96, 42, WHITE, "CENTER", 0.01)
    else:
        for k, line in enumerate(lines):
            text(line, w / 2, h - 210 + k * 62, 48, WHITE, "CENTER", 0.01)


def title(cut, w, h):
    # Under the first star, which is in the middle of the frame.
    y = h / 2 + (140 if cut == "wide" else 170)
    text("Quest Display", w / 2, y, 92 if cut == "wide" else 88, WHITE, "CENTER", 0.28, caps=True)
    text("Your Mac\u2019s screens in a Meta Quest 3", w / 2, y + 88, 44 if cut == "wide" else 48, DIM, "CENTER",
         0.02)


NBH = "\u2011"   # a non-breaking hyphen: Inter spaces it like a letter, not a word break
STATS = [("120 fps", f"in every pre{NBH}rendered room"), (f"USB{NBH}C", "to a Meta Quest 3"),
         (f"Path{NBH}traced", "in Cycles")]


def end(cut, w, h, name, clip):
    if cut == "wide":
        if clip:    # words on the left, the clip on the right
            cx = 500
            text("Quest Display", cx, 230, 62, WHITE, "CENTER", 0.28, caps=True)
            for k, (big, small) in enumerate(STATS):
                y = 400 + k * 165
                text(big, cx, y, 66, GOLD, "CENTER", 0.0)
                text(small, cx, y + 60, 38, DIM, "CENTER", 0.02)
            if name:
                text(name, cx, 930, 36, WHITE, "CENTER", 0.06)
        else:
            text("Quest Display", w / 2, 290, 84, WHITE, "CENTER", 0.28, caps=True)
            rule(w / 2 - 44, 372, 88)
            for k, (big, small) in enumerate(STATS):
                x = w / 2 + (k - 1) * 540
                text(big, x, 530, 80, GOLD, "CENTER", 0.0)
                text(small, x, 610, 40, DIM, "CENTER", 0.02)
            if name:
                text(name, w / 2, 820, 40, WHITE, "CENTER", 0.06)
    else:
        if clip:    # the clip in the top half, the words below
            text("Quest Display", w / 2, 740, 58, WHITE, "CENTER", 0.28, caps=True)
            for k, (big, small) in enumerate(STATS):
                y = 850 + k * 128
                text(big, w / 2, y, 56, GOLD, "CENTER", 0.0)
                text(small, w / 2, y + 50, 36, DIM, "CENTER", 0.02)
            if name:
                text(name, w / 2, 1275, 34, WHITE, "CENTER", 0.06)
        else:
            text("Quest Display", w / 2, 300, 80, WHITE, "CENTER", 0.28, caps=True)
            rule(w / 2 - 44, 382, 88)
            for k, (big, small) in enumerate(STATS):
                y = 540 + k * 190
                text(big, w / 2, y, 84, GOLD, "CENTER", 0.0)
                text(small, w / 2, y + 72, 46, DIM, "CENTER", 0.02)
            if name:
                text(name, w / 2, 1170, 46, WHITE, "CENTER", 0.06)


CARDS = {
    "title": lambda cut, w, h, o: title(cut, w, h),
    "starry": lambda cut, w, h, o: caption(cut, "Starry", w, h),
    "cinema": lambda cut, w, h, o: caption(cut, "Cinema", w, h),
    "library": lambda cut, w, h, o: caption(cut, "Library", w, h),
    "great_hall": lambda cut, w, h, o: caption(cut, "Great hall", w, h),
    "wire": lambda cut, w, h, o: caption(cut, "Wireframe", w, h),
    "clay": lambda cut, w, h, o: caption(cut, "Clay", w, h),
    "textures": lambda cut, w, h, o: caption(cut, "Textures", w, h),
    "light": lambda cut, w, h, o: caption(cut, "Path-traced light", w, h),
    "atlas_a": lambda cut, w, h, o: subtitle(cut, ["Each room is path\u2011traced once,", "as a 3D 360° image"], w, h),
    "atlas_b": lambda cut, w, h, o: subtitle(cut, ["Six cube faces per eye:", "all the headset has to show"], w, h),
    "end": lambda cut, w, h, o: end(cut, w, h, o["name"], o["clip"]),
}


def render_card(cut, name, opts):
    w, h = {"wide": shots.WIDE, "feed": shots.FEED}[cut]
    scene = common.reset()
    CARDS[name](cut, w, h, opts)
    cam_data = bpy.data.cameras.new("cards")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = max(w, h)
    cam = bpy.data.objects.new("cards", cam_data)
    cam.location = (w / 2, -h / 2, 10)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "FLAT"
    shading.color_type = "MATERIAL"
    shading.show_object_outline = False
    shading.show_cavity = False
    shading.show_shadows = False
    scene.display.render_aa = "32"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    r.film_transparent = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.color_depth = "16"
    path = os.path.join(shots.BUILD, "cards", cut, name + ".png")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    r.filepath = path
    bpy.ops.render.render(write_still=True)
    shade(path)
    print("card", path)


def shade(path, radius=14, strength=0.55):
    """A soft dark shadow under the words, so they stay legible over stars and lit rooms."""
    import OpenImageIO as oiio
    algo = oiio.ImageBufAlgo
    card = oiio.ImageBuf(path)                       # read premultiplied
    w, h = card.spec().width, card.spec().height
    alpha = algo.channels(card, (3,))
    small = oiio.ImageBuf(oiio.ImageSpec(w // 4, h // 4, 1, oiio.FLOAT))
    algo.resize(small, alpha)
    kernel = algo.make_kernel("gaussian", radius, radius)
    blurred = algo.convolve(small, kernel)
    soft = oiio.ImageBuf(oiio.ImageSpec(w, h, 1, oiio.FLOAT))
    algo.resize(soft, blurred)
    soft = algo.clamp(algo.mul(soft, strength * 2.0), 0.0, strength)
    zero = algo.zero(oiio.ROI(0, w, 0, h, 0, 1, 0, 3))
    shadow = algo.channels(algo.channel_append(zero, soft), (0, 1, 2, 3), newchannelnames=("R", "G", "B", "A"))
    result = algo.over(card, shadow)
    result.set_write_format(oiio.UINT16)
    result.write(path)


def main():
    opts = {"name": stage.flag("--name", ""), "clip": "--clip" in stage.argv()}
    for cut in ("wide", "feed"):
        for name in CARDS:
            render_card(cut, name, opts)


main()
