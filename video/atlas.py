"""The atlas shot: a room's stereo 360° pair folds into the two cube atlases the headset loads.

    blender -b --factory-startup -P atlas.py -- [--room great_hall] [--test 1,80,140,216] [--first A --last B]

The left and right eyes' panoramas (quest/environments/build/<room>_L.png, _R.png; rebuilt from the shipped
atlases if those are gone) curl into globes, which spin once and square up into cubes. Each cube then opens
and its six faces fly to their places in the atlas: 3 × 2 faces in OpenGL cube-map order (+X −X +Y / −Y +Z −Z),
each in OpenGL's texel order, exactly as common.cube_atlas writes left.jpg and right.jpg (so they look mirrored,
as those files do).

Every surface looks its colour up from the panorama by direction (a per-vertex attribute), so the globe, the
cube and the atlas all show the same picture. Layout units: the central 1080 × 1080 of the frame (what both
cuts show) is ±1.
"""
import math
import os
import sys

import bpy
import numpy as np
import OpenImageIO as oiio
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shots  # noqa: E402
import stage  # noqa: E402
from stage import common  # noqa: E402

FRAMES = shots.SHOTS["atlas"]
PANO_W = 1.6                     # each flat panorama's width (height half that)
RHO = PANO_W / (2 * math.pi)     # radius of the cylinder it curls into
SPHERE = 0.33                    # the globe's radius
HALF = 0.235                     # half a cube face (and half a face in the atlas)
GAP = 0.006                      # between faces in the atlas, so the six read as six
EYES = {"L": 0.47, "R": -0.47}   # each eye's height on screen: left above, right below
ATLAS_Z = {"L": 0.5, "R": -0.5}
BEND_KEYS = 10
# Timing (frames)
CURL = (26, 58)          # flat → cylinder
ROUND = (58, 80)         # cylinder → globe
SWAP = 80                # the globe's mesh changes from the panorama's grid to six cube faces (same picture)
SPIN = (80, 140)         # one turn, tilting to show the top
SQUARE = (104, 136)      # globe → cube
OPEN = 140               # faces start to leave the cube
FLIGHT = 30              # frames each face takes
STAGGER = 5


def smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def phase(f, span):
    return smooth((f - span[0]) / (span[1] - span[0]))


# ---------------------------------------------------------------------------------------------------------
# The panoramas


def panorama(room, eye):
    """The room's 360° image for `eye`, at 4096 × 2048 (cached in build/atlas/)."""
    folder = os.path.join(shots.BUILD, "atlas")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, f"{room}_{eye}.png")
    if os.path.exists(out):
        return out
    source = os.path.join(shots.ENVIRONMENTS, "build", f"{room}_{eye}.png")
    if os.path.exists(source):
        buf = oiio.ImageBufAlgo.resize(oiio.ImageBuf(source), roi=oiio.ROI(0, 4096, 0, 2048, 0, 1, 0, 3))
        buf.write(out)
    else:  # rebuild the panorama from the shipped atlas (cube → equirectangular)
        name = {"L": "left.jpg", "R": "right.jpg"}[eye]
        atlas = oiio.ImageBuf(os.path.join(shots.REPO, "quest", "app", "src", "main", "assets", "environments",
                                           room, name)).get_pixels(oiio.FLOAT)[..., :3]
        face = atlas.shape[1] // 3
        h, w = 2048, 4096
        v, u = np.mgrid[0:h, 0:w].astype(np.float32) + 0.5
        lon = (u / w - 0.5) * 2 * np.pi
        lat = (0.5 - v / h) * np.pi
        # Blender axes → OpenXR (x right, y up, −z forward)
        bx, by, bz = np.cos(lat) * np.sin(lon), np.cos(lat) * np.cos(lon), np.sin(lat)
        x, y, z = bx, bz, -by
        result = np.zeros((h, w, 3), np.float32)
        ax, ay, az = np.abs(x), np.abs(y), np.abs(z)
        for index in range(6):
            if index == 0:
                m, s, t = (ax >= ay) & (ax >= az) & (x > 0), -z / ax, -y / ax
            elif index == 1:
                m, s, t = (ax >= ay) & (ax >= az) & (x <= 0), z / ax, -y / ax
            elif index == 2:
                m, s, t = (ay > ax) & (ay >= az) & (y > 0), x / ay, z / ay
            elif index == 3:
                m, s, t = (ay > ax) & (ay >= az) & (y <= 0), x / ay, -z / ay
            elif index == 4:
                m, s, t = (az > ax) & (az > ay) & (z > 0), x / az, -y / az
            else:
                m, s, t = (az > ax) & (az > ay) & (z <= 0), -x / az, -y / az
            row, column = divmod(index, 3)
            px = np.clip(((s + 1) / 2 * face).astype(int), 0, face - 1) + column * face
            py = np.clip(((t + 1) / 2 * face).astype(int), 0, face - 1) + row * face
            result[m] = atlas[py[m], px[m]]
        spec = oiio.ImageSpec(w, h, 3, oiio.UINT8)
        o = oiio.ImageOutput.create(out)
        o.open(out, spec)
        o.write_image(result)
        o.close()
    return out


def pano_material(eye, path):
    """Emission looked up in the panorama by the per-vertex direction `dir` (Blender axes, +Y forward)."""
    m = bpy.data.materials.new(f"panorama {eye}")
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    d = sh.node("ShaderNodeAttribute", attribute_name="dir", attribute_type="GEOMETRY").outputs["Vector"]
    dx, dy, dz = sh.xyz(d)
    length = sh.vec("LENGTH", d)
    u = sh.add(0.5, sh.div(sh.math("ARCTAN2", dx, dy), 2 * math.pi))
    v = sh.add(0.5, sh.div(sh.math("ARCSINE", sh.div(dz, length)), math.pi))
    tex = sh.node("ShaderNodeTexImage", {"Vector": sh.combine(u, v, 0.0)})
    tex.image = bpy.data.images.load(path, check_existing=True)
    tex.extension = "REPEAT"
    tex.interpolation = "Cubic"
    level = stage.value_node(tree, "level", [1.0] * FRAMES)
    emission = sh.node("ShaderNodeEmission", {"Color": tex.outputs["Color"], "Strength": level})
    sh.output(emission.outputs[0])
    return m


def mesh_with_dirs(name, vertices, faces, dirs, material_):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    attribute = mesh.attributes.new("dir", "FLOAT_VECTOR", "POINT")
    attribute.data.foreach_set("vector", [c for d in dirs for c in d])
    mesh.materials.append(material_)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def visible_between(obj, first, last):
    """Shown for frames first…last only."""
    for f, hidden in ((1, first > 1), (first, False), (last + 1, True)):
        if f <= FRAMES:
            obj.hide_render = hidden
            obj.keyframe_insert("hide_render", frame=f)


# ---------------------------------------------------------------------------------------------------------
# Flat → cylinder → globe: the panorama's own grid


def globe_mesh(eye, material_, columns=160, rows=80):
    centre = Vector((0, 0, EYES[eye]))
    verts, dirs, lonlat = [], [], []
    for j in range(rows + 1):
        lat = -math.pi / 2 + math.pi * j / rows
        for i in range(columns + 1):
            lon = -math.pi + 2 * math.pi * i / columns
            lonlat.append((lon, lat))
            dirs.append((math.cos(lat) * math.sin(lon), math.cos(lat) * math.cos(lon), math.sin(lat)))
            verts.append(centre + Vector((RHO * lon, 0.0, RHO * lat)))
    faces = []
    for j in range(rows):
        for i in range(columns):
            a = j * (columns + 1) + i
            faces.append((a, a + 1, a + columns + 2, a + columns + 1))
    obj = mesh_with_dirs(f"panorama {eye}", verts, faces, dirs, material_)
    obj.shape_key_add(name="flat")
    keys = []
    for k in range(1, BEND_KEYS + 1):
        b = k / BEND_KEYS
        key = obj.shape_key_add(name=f"bend {k}", from_mix=False)
        for point, (lon, lat) in zip(key.data, lonlat):
            point.co = centre + Vector(((RHO / b) * math.sin(lon * b), (RHO / b) * (1 - math.cos(lon * b)),
                                        RHO * lat))
        keys.append(key)
    globe = obj.shape_key_add(name="globe", from_mix=False)
    middle = centre + Vector((0, RHO, 0))
    for point, (lon, lat) in zip(globe.data, lonlat):
        point.co = middle + SPHERE * Vector((math.cos(lat) * math.sin(lon), -math.cos(lat) * math.cos(lon),
                                              math.sin(lat)))
    keys.append(globe)
    # Bend b = k/BEND_KEYS reached in turn over CURL, then the globe over ROUND: two neighbouring keys at a time.
    for f in range(1, FRAMES + 1):
        weights = [0.0] * len(keys)
        if f >= ROUND[0]:
            t = phase(f, ROUND)
            weights[-2], weights[-1] = 1 - t, t
        else:
            x = phase(f, CURL) * BEND_KEYS          # 0 … BEND_KEYS
            if x > 0:
                k = min(int(math.ceil(x)), BEND_KEYS)
                lower = x - (k - 1)
                weights[k - 1] = lower
                if k >= 2:
                    weights[k - 2] = 1 - lower
        for key, w in zip(keys, weights):
            key.value = w
            key.keyframe_insert("value", frame=f)
    visible_between(obj, 1, SWAP)
    return obj, middle


# ---------------------------------------------------------------------------------------------------------
# Globe → cube → atlas: six faces


def openxr_to_blender(x, y, z):
    return (x, -z, y)


FACE_AXES = {   # common._face_directions: direction = centre + s · along + t · down (OpenXR)
    0: ((1, 0, 0), (0, 0, -1), (0, -1, 0)),
    1: ((-1, 0, 0), (0, 0, 1), (0, -1, 0)),
    2: ((0, 1, 0), (1, 0, 0), (0, 0, 1)),
    3: ((0, -1, 0), (1, 0, 0), (0, 0, -1)),
    4: ((0, 0, 1), (1, 0, 0), (0, -1, 0)),
    5: ((0, 0, -1), (-1, 0, 0), (0, -1, 0)),
}


def mirror(v):
    """Room direction → where it sits on the globe, seen from the camera: the panorama's middle (+Y) at the
    front (−Y), its right (+X) on the right."""
    return Vector((v.x, -v.y, v.z))


def cube_faces(eye, material_, middle, n=40):
    faces = []
    for index, (centre, along, down) in FACE_AXES.items():
        c, e_s, e_t = (Vector(openxr_to_blender(*a)) for a in (centre, along, down))
        n_w, s_w, t_w = mirror(c), mirror(e_s), mirror(e_t)
        # The face lies flat in its own x (s) and −z (t) and is turned onto the cube by `rot`.
        rot = Matrix((s_w, (-t_w).cross(s_w), -t_w)).transposed()
        verts, dirs, ball = [], [], []
        for j in range(n + 1):
            t = -1 + 2 * j / n
            for i in range(n + 1):
                s = -1 + 2 * i / n
                d = c + s * e_s + t * e_t
                dirs.append(tuple(d))
                verts.append((s * HALF, 0.0, -t * HALF))
                on_globe = SPHERE * mirror(d.normalized()) - HALF * n_w
                ball.append(rot.transposed() @ on_globe)
        quads = []
        for j in range(n):
            for i in range(n):
                a = j * (n + 1) + i
                quads.append((a, a + n + 1, a + n + 2, a + 1))
        obj = mesh_with_dirs(f"face {eye} {index}", verts, quads, dirs, material_)
        obj.rotation_mode = "QUATERNION"
        obj.shape_key_add(name="square")
        globe = obj.shape_key_add(name="globe", from_mix=False)
        for point, co in zip(globe.data, ball):
            point.co = co
        for f in range(1, FRAMES + 1):
            globe.value = 1 - phase(f, SQUARE)
            globe.keyframe_insert("value", frame=f)
        visible_between(obj, SWAP, FRAMES)
        faces.append((obj, index, rot.to_quaternion(), HALF * n_w))
    # Where each face lands: its slot in the 3 × 2 atlas, flat, facing the camera.
    order = [5, 0, 1, 2, 3, 4]      # the face towards the camera first, then the rest
    atlas_centre = Vector((0, 0, ATLAS_Z[eye]))
    for obj, index, cube_rot, offset in faces:
        row, column = divmod(index, 3)
        slot = atlas_centre + Vector(((column - 1) * (2 * HALF + GAP), 0, (0.5 - row) * (2 * HALF + GAP)))
        start = OPEN + STAGGER * order.index(index)
        for f in range(1, FRAMES + 1):
            spin = phase(f, SPIN)
            turn = Quaternion((0, 0, 1), 2 * math.pi * spin) @ Quaternion((1, 0, 0), math.radians(22) *
                                                                          math.sin(math.pi * spin))
            on_cube_loc = middle + turn @ offset
            on_cube_rot = turn @ cube_rot
            t = smooth((f - start) / FLIGHT)
            location = on_cube_loc.lerp(slot, t) + Vector((0, -0.35 * math.sin(math.pi * t), 0))
            rotation = on_cube_rot.slerp(Quaternion(), t)
            obj.location = location
            obj.rotation_quaternion = rotation
            obj.keyframe_insert("location", frame=f)
            obj.keyframe_insert("rotation_quaternion", frame=f)
    return [f[0] for f in faces]


# ---------------------------------------------------------------------------------------------------------
# Labels


def label(text, location, size, align="LEFT", show=(1, FRAMES), tracking=0.12, level=0.75):
    curve = bpy.data.curves.new(text, "FONT")
    curve.body = text
    curve.font = bpy.data.fonts.load(FONT, check_existing=True)
    curve.size = size
    curve.space_character = 1 + tracking
    curve.align_x = align
    curve.align_y = "BOTTOM"
    m = bpy.data.materials.new("label " + text)
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = common.Shader(tree)
    values = [level * smooth((f - show[0]) / 10) * (1 - smooth((f - show[1] + 10) / 10))
              for f in range(1, FRAMES + 1)]
    strength = stage.value_node(tree, "fade", values)
    emission = sh.node("ShaderNodeEmission", {"Color": (1.0, 0.96, 0.9), "Strength": strength})
    clear = sh.node("ShaderNodeBsdfTransparent")
    mix = sh.node("ShaderNodeMixShader", {"Fac": sh.math("MINIMUM", sh.mul(strength, 4.0), 1.0)})
    sh.set(mix.inputs[1], clear.outputs[0])
    sh.set(mix.inputs[2], emission.outputs[0])
    sh.output(mix.outputs[0])
    curve.materials.append(m)
    obj = bpy.data.objects.new(text, curve)
    obj.location = location
    obj.rotation_euler = (math.pi / 2, 0, 0)
    bpy.context.scene.collection.objects.link(obj)
    return obj


FONT = os.path.join(os.path.dirname(bpy.app.binary_path), "..", "Resources", bpy.app.version_string[:3],
                    "datafiles", "fonts", "Inter.woff2")


def main():
    room = stage.flag("--room", "great_hall")
    scene = common.reset()
    world = bpy.data.worlds.new("black")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)
    scene.world = world
    for eye in ("L", "R"):
        m = pano_material(eye, panorama(room, eye))
        _, middle = globe_mesh(eye, m)
        cube_faces(eye, m, middle)
    names = {"L": ("LEFT EYE", "left.jpg"), "R": ("RIGHT EYE", "right.jpg")}
    for eye, z in EYES.items():
        top = z + PANO_W / 4
        label(names[eye][0], (-PANO_W / 2, -0.01, top + 0.025), 0.042, show=(8, CURL[0] + 14))
        label("360° × 180°", (PANO_W / 2, -0.01, top + 0.025), 0.042, "RIGHT", show=(8, CURL[0] + 14))
        a_top = ATLAS_Z[eye] + 2 * HALF + GAP
        label(names[eye][1], (-3 * HALF - GAP, -0.01, a_top + 0.02), 0.042, show=(OPEN + 50, FRAMES + 20))
        label("6 × 2560²", (3 * HALF + GAP, -0.01, a_top + 0.02), 0.042, "RIGHT", show=(OPEN + 50, FRAMES + 20))

    data = bpy.data.cameras.new("atlas camera")
    data.lens = 70.0
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = 36.0
    cam = bpy.data.objects.new("atlas camera", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    distance = data.lens / (36.0 * shots.FEED[0] / shots.WIDTH / 2)   # ±1 fills the middle 1080 × 1080
    path = [Vector((0, -distance * 1.04, 0)), Vector((0.06, -distance * 1.0, 0.02)),
            Vector((0, -distance * 0.98, 0))]
    stage.camera_path(scene, FRAMES, path, [Vector((0, 0.3, 0))], lens=70.0, ease_amount=0.3)
    cam.data.lens = 70.0

    stage.film(scene, {"view": "Standard", "exposure": 0.0}, samples=stage.flag("--samples", 64, int),
               threshold=0.01, min_samples=32)
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    test = stage.flag("--test")
    if test:
        scene.render.resolution_percentage = int(stage.flag("--scale", 1.0, float) * 100)
        folder = os.path.join(shots.BUILD, "tests")
        os.makedirs(folder, exist_ok=True)
        for f in (int(v) for v in test.split(",")):
            stage.still(scene, f, os.path.join(folder, f"atlas_{f:04d}.png"))
        return
    stage.render(scene, "atlas", stage.flag("--first", None, int), stage.flag("--last", None, int))


main()
