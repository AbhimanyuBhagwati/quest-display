"""Shared set-up for the theater's pre-rendered surroundings.

Each scene script builds a room in Blender around a seated viewer and calls `render(...)`. Cycles path-traces
it as a stereo 360° image pair (omni-directional stereo, so it is 3D whichever way you look), which is then
resampled into six cube faces per eye and saved as two JPEG atlases the headset shows as cube layers:

    quest/app/src/main/assets/environments/<name>/left.jpg, right.jpg

Atlas layout: 3 × 2 faces in OpenGL cube-map order, +X −X +Y / −Y +Z −Z, each face stored top row first in
OpenGL's (s, t) texel order, so the headset can upload it with no flipping.

Coordinates: Blender's, with the viewer's eyes at the origin looking along +Y, Z up, and the floor
`EYE_TO_FLOOR` below (it matches the theater's floor). In OpenXR terms +Y is forward (−Z) and Z is up (+Y).

Run through render.sh: blender -b --factory-startup -P <scene>.py -- [--preview] [--width N] [--samples N]
"""

import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Vector
import OpenImageIO as oiio

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "app", "src", "main", "assets", "environments")
WORK = os.path.join(HERE, "build")
TEXTURES = os.path.join(HERE, "textures")
EYE_TO_FLOOR = 1.25
INTEROCULAR = 0.064


def options():
    """--preview: small and quick. --width N, --samples N: override. --crop u0,u1,v0,v1: render only that part of
    the 360° image (fractions; v from the bottom) at full size, to judge detail, and keep it as a PNG."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"preview": "--preview" in argv, "width": None, "samples": None, "crop": None,
            "denoise": "--no-denoise" not in argv}
    for key in ("width", "samples"):
        flag = "--" + key
        if flag in argv:
            opts[key] = int(argv[argv.index(flag) + 1])
    if "--crop" in argv:
        opts["crop"] = [float(x) for x in argv[argv.index("--crop") + 1].split(",")]
    return opts


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    return scene


# ---------------------------------------------------------------------------------------------------------
# Materials


def material(name, color=(0.8, 0.8, 0.8), roughness=0.5, metallic=0.0, emission=None, strength=1.0, **inputs):
    """A Principled BSDF material. `inputs` sets any other socket by name (spaces as underscores)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1)
        bsdf.inputs["Emission Strength"].default_value = strength
    for key, value in inputs.items():
        bsdf.inputs[key.replace("_", " ")].default_value = value
    return m


def emitter(name, color, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    nodes.clear()
    e = nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*color, 1)
    e.inputs["Strength"].default_value = strength
    out = nodes.new("ShaderNodeOutputMaterial")
    m.node_tree.links.new(e.outputs[0], out.inputs[0])
    return m


def image_node(tree, path, colour=True, projection="BOX", vector=None):
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = bpy.data.images.load(path, check_existing=True)
    node.image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    node.projection = projection
    node.projection_blend = 0.25
    if vector is not None:
        tree.links.new(vector, node.inputs["Vector"])
    return node


def pbr(name, folder, scale=1.0, tint=None, roughness_scale=1.0, normal_strength=1.0, projection="BOX", bump=0.0):
    """A material from a Poly Haven texture set in textures/<folder> (diff, rough, nor_gl), box-projected on
    object coordinates so generated meshes need no UVs. `scale`: metres per texture repeat. `bump`: relief from
    the set's displacement map (strength), on top of its normal map."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    coords = tree.nodes.new("ShaderNodeTexCoord")
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1 / scale,) * 3
    tree.links.new(coords.outputs["Object" if projection == "BOX" else "UV"], mapping.inputs["Vector"])
    base = os.path.join(TEXTURES, folder, folder)
    diffuse = image_node(tree, base + "_diff.jpg", True, projection, mapping.outputs[0])
    colour = diffuse.outputs["Color"]
    if tint is not None:
        mix = tree.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        tree.links.new(colour, mix.inputs["A"])
        mix.inputs["B"].default_value = (*tint, 1)
        colour = mix.outputs["Result"]
    tree.links.new(colour, bsdf.inputs["Base Color"])
    rough = image_node(tree, base + "_rough.jpg", False, projection, mapping.outputs[0])
    if roughness_scale != 1.0:
        math_node = tree.nodes.new("ShaderNodeMath")
        math_node.operation = "MULTIPLY"
        math_node.inputs[1].default_value = roughness_scale
        tree.links.new(rough.outputs["Color"], math_node.inputs[0])
        tree.links.new(math_node.outputs[0], bsdf.inputs["Roughness"])
    else:
        tree.links.new(rough.outputs["Color"], bsdf.inputs["Roughness"])
    normal_path = base + "_nor_gl.jpg"
    if os.path.exists(normal_path):
        nor = image_node(tree, normal_path, False, projection, mapping.outputs[0])
        nmap = tree.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        tree.links.new(nor.outputs["Color"], nmap.inputs["Color"])
        tree.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    disp_path = base + "_disp.jpg"
    if bump > 0 and os.path.exists(disp_path):
        disp = image_node(tree, disp_path, False, projection, mapping.outputs[0])
        bump_node = tree.nodes.new("ShaderNodeBump")
        bump_node.inputs["Strength"].default_value = bump
        bump_node.inputs["Distance"].default_value = 0.02 * scale
        tree.links.new(disp.outputs["Color"], bump_node.inputs["Height"])
        if bsdf.inputs["Normal"].is_linked:
            tree.links.new(bsdf.inputs["Normal"].links[0].from_socket, bump_node.inputs["Normal"])
        tree.links.new(bump_node.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def prism(name, profile, thickness, material_=None):
    """A convex flat shape (points (a, b), counter-clockwise) extruded `thickness` along local X, the shape
    lying in local Y (a) and Z (b)."""
    n = len(profile)
    verts = [(-thickness / 2, a, b) for a, b in profile] + [(thickness / 2, a, b) for a, b in profile]
    faces = [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    fix_normals(mesh)
    if material_ is not None:
        mesh.materials.append(material_)
    return mesh


def pointed_arch(width, bottom, spring, rise, steps=16):
    """Outline of a pointed (lancet) opening, counter-clockwise: straight sides from `bottom` to `spring`, then
    two arcs meeting `rise` above it."""
    c = (rise * rise - width * width / 4) / width      # each arc's centre, on the springing line
    radius = c + width / 2
    pts = [(-width / 2, bottom), (width / 2, bottom), (width / 2, spring)]
    apex_angle = math.atan2(rise, c)                    # right arc, centred at a = −c
    for i in range(1, steps):
        t = apex_angle * i / steps
        pts.append((-c + radius * math.cos(t), spring + radius * math.sin(t)))
    pts.append((0.0, spring + rise))
    for i in range(steps - 1, 0, -1):
        t = apex_angle * i / steps
        pts.append((c - radius * math.cos(t), spring + radius * math.sin(t)))
    pts.append((-width / 2, spring))
    return pts


class Shader:
    """Terse shader-node building. Values are sockets (linked) or plain numbers/tuples (set)."""

    def __init__(self, tree):
        self.tree = tree

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        elif value is not None:
            if isinstance(value, tuple) and len(value) == 3 and len(socket.default_value) == 4:
                value = (*value, 1)
            socket.default_value = value

    def node(self, kind, inputs=None, **props):
        n = self.tree.nodes.new(kind)
        for key, value in props.items():
            setattr(n, key, value)
        for key, value in (inputs or {}).items():
            self.set(n.inputs[key], value)
        return n

    def math(self, operation, a, b=0.0, c=0.0, clamp=False):
        n = self.tree.nodes.new("ShaderNodeMath")
        n.operation = operation
        n.use_clamp = clamp
        for i, value in enumerate((a, b, c)):
            self.set(n.inputs[i], value)
        return n.outputs[0]

    def add(self, a, b):
        return self.math("ADD", a, b)

    def mul(self, a, b):
        return self.math("MULTIPLY", a, b)

    def sub(self, a, b):
        return self.math("SUBTRACT", a, b)

    def div(self, a, b):
        return self.math("DIVIDE", a, b)

    def vec(self, operation, a, b=None, scale=None):
        n = self.tree.nodes.new("ShaderNodeVectorMath")
        n.operation = operation
        self.set(n.inputs[0], a)
        if b is not None:
            self.set(n.inputs[1], b)
        if scale is not None:
            self.set(n.inputs["Scale"], scale)
        return n.outputs["Value" if operation in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else "Vector"]

    def xyz(self, vector):
        n = self.node("ShaderNodeSeparateXYZ", {"Vector": vector})
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def combine(self, x, y, z):
        return self.node("ShaderNodeCombineXYZ", {"X": x, "Y": y, "Z": z}).outputs[0]

    def rgb(self, colour):
        return self.xyz(colour)

    def mix(self, factor, a, b, blend="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.set(n.inputs["Factor"], factor)
        self.set(n.inputs["A"], a)
        self.set(n.inputs["B"], b)
        return n.outputs["Result"]

    def remap(self, value, from_min, from_max, to_min=0.0, to_max=1.0, smooth=False):
        """Map from_min…from_max to to_min…to_max, clamped (smooth: smoothstep)."""
        n = self.node("ShaderNodeMapRange", {"Value": value, "From Min": from_min, "From Max": from_max,
                                             "To Min": to_min, "To Max": to_max}, clamp=True,
                      interpolation_type="SMOOTHSTEP" if smooth else "LINEAR")
        return n.outputs["Result"]

    def scale_colour(self, colour, factor):
        return self.mix(1.0, colour, self.combine(factor, factor, factor), "MULTIPLY")

    def noise(self, vector, scale, detail=4.0, roughness=0.5, dimensions="3D"):
        n = self.node("ShaderNodeTexNoise", {"Vector": vector, "Scale": scale, "Detail": detail,
                                             "Roughness": roughness}, noise_dimensions=dimensions)
        return n.outputs["Fac"]

    def voronoi(self, vector, scale, dimensions="3D", randomness=1.0):
        n = self.node("ShaderNodeTexVoronoi", {"Vector": vector, "Scale": scale, "Randomness": randomness},
                      voronoi_dimensions=dimensions)
        return n.outputs["Distance"], n.outputs["Color"]

    def blackbody(self, kelvin):
        return self.node("ShaderNodeBlackbody", {"Temperature": kelvin}).outputs[0]

    def output(self, shader):
        out = self.tree.nodes.get("Material Output") or self.tree.nodes.new("ShaderNodeOutputMaterial")
        self.tree.links.new(shader, out.inputs["Surface"])


def stars(sh, position, layers, sky=False):
    """Emission colour of a star field. `position`: metres on a flat surface (scattered in 2D), or with `sky`, a
    unit direction (scattered in 3D, each point projected onto the sphere, sizes in radians). `layers`: (cells
    per unit, fraction lit, radius, peak strength, halo) — a star is a sharp Gaussian core plus a faint wide halo,
    the glow an eye sees around a bright point. Brightness follows a steep power law (a few bright, many faint)
    and colour a spread of temperatures."""
    total = None
    for cells, fraction, radius, peak, halo in layers:
        voronoi = sh.node("ShaderNodeTexVoronoi", {"Vector": position, "Scale": cells, "Randomness": 1.0},
                          voronoi_dimensions="3D" if sky else "2D")
        r1, r2, r3 = sh.rgb(voronoi.outputs["Color"])
        if sky:  # angle between the view direction and the feature point pushed out onto the sphere
            point = sh.vec("NORMALIZE", voronoi.outputs["Position"])
            d = sh.vec("DISTANCE", sh.vec("NORMALIZE", position), point)
        else:
            d = sh.div(voronoi.outputs["Distance"], cells)
        core = sh.math("EXPONENT", sh.mul(sh.div(sh.mul(d, d), radius * radius), -1.0))
        glow = sh.math("EXPONENT", sh.mul(sh.div(d, radius * 4), -1.0))
        shape = sh.add(core, sh.mul(glow, halo))
        lit = sh.math("LESS_THAN", r2, fraction)
        brightness = sh.mul(sh.add(0.08, sh.math("POWER", r1, 4.0)), peak)
        strength = sh.mul(sh.mul(shape, lit), brightness)
        colour = sh.blackbody(sh.add(3400.0, sh.mul(r3, 5200.0)))
        layer = sh.scale_colour(colour, strength)
        total = layer if total is None else sh.mix(1.0, total, layer, "ADD")
    return total


# ---------------------------------------------------------------------------------------------------------
# Geometry helpers


def mesh_object(name, vertices, faces, material_=None, smooth=False):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    if smooth:
        mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if material_ is not None:
        obj.data.materials.append(material_)
    return obj


def box(name, center, size, material_=None, bevel=0.0, segments=3):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    obj = bpy.context.object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(scale=True)
    if bevel > 0:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = segments
        mod.limit_method = "NONE"
        obj.data.shade_smooth()
        obj.modifiers.new("normals", "WEIGHTED_NORMAL").keep_sharp = True
    if material_ is not None:
        obj.data.materials.append(material_)
    return obj


def point_light(name, location, power, color=(1, 1, 1), radius=0.05):
    data = bpy.data.lights.new(name, "POINT")
    data.energy = power
    data.color = color
    data.shadow_soft_size = radius
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def area_light(name, location, rotation, size, power, color=(1, 1, 1), shape="RECTANGLE"):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = color
    data.shape = shape
    if isinstance(size, tuple):
        data.size, data.size_y = size
    else:
        data.size = size
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    obj.rotation_euler = rotation
    bpy.context.scene.collection.objects.link(obj)
    return obj


def cylinder(name, location, radius, depth, material_=None, vertices=32, rotation=(0, 0, 0), smooth=True):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location,
                                        rotation=rotation)
    obj = bpy.context.object
    obj.name = name
    if smooth:
        obj.data.shade_smooth()
        obj.data.set_sharp_from_angle(angle=math.radians(40))
    if material_ is not None:
        obj.data.materials.append(material_)
    return obj


def sphere(name, location, radius, material_=None, segments=48):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=segments // 2, radius=radius,
                                         location=location)
    obj = bpy.context.object
    obj.name = name
    obj.data.shade_smooth()
    if material_ is not None:
        obj.data.materials.append(material_)
    return obj


def lathe_mesh(name, profile, segments=32):
    """A mesh turned on a lathe: `profile` is [(radius, height), ...] from bottom to top, around local Z."""
    vertices, faces = [], []
    rings = len(profile)
    for i in range(segments):
        a = 2 * math.pi * i / segments
        for radius, height in profile:
            vertices.append((radius * math.cos(a), radius * math.sin(a), height))
    for i in range(segments):
        j = (i + 1) % segments
        for k in range(rings - 1):
            faces.append((i * rings + k, j * rings + k, j * rings + k + 1, i * rings + k + 1))
    bottom, top = len(vertices), len(vertices) + 1
    vertices += [(0, 0, profile[0][1]), (0, 0, profile[-1][1])]
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((j * rings, i * rings, bottom))
        faces.append((i * rings + rings - 1, j * rings + rings - 1, top))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    fix_normals(mesh)
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=math.radians(50))
    return mesh


def fix_normals(mesh):
    """Points every face of a closed mesh outwards."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def instance(name, mesh, location, rotation=(0, 0, 0), scale=(1, 1, 1), material_=None):
    """An object sharing `mesh` (cheap: thousands of balusters cost one mesh)."""
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = rotation
    obj.scale = scale
    bpy.context.scene.collection.objects.link(obj)
    if material_ is not None and not mesh.materials:
        mesh.materials.append(material_)
    return obj


class MeshBuilder:
    """Collects many boxes (or other quads) into one mesh, with optional per-face attributes and UVs, so a
    room's casework or ten thousand books cost one object."""

    # A box's corners, 0…7 = (x0|x1, y0|y1, z0|z1) as below, and its sides wound outwards.
    CORNERS = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))
    SIDES = {"-z": (0, 3, 2, 1), "+z": (4, 5, 6, 7), "-y": (0, 1, 5, 4), "+y": (2, 3, 7, 6), "-x": (3, 0, 4, 7),
             "+x": (1, 2, 6, 5)}
    UV = ((0, 0), (1, 0), (1, 1), (0, 1))

    def __init__(self):
        self.vertices, self.faces, self.uvs = [], [], []
        self.attributes = {}

    def quad(self, corners, uv=UV, **attributes):
        base = len(self.vertices)
        self.vertices.extend(corners)
        self.faces.append((base, base + 1, base + 2, base + 3))
        self.uvs.append(tuple(uv))
        for key, value in attributes.items():
            self.attributes.setdefault(key, []).append(value)

    def box(self, lo, hi, transform=None, parts=None, **attributes):
        """An axis-aligned box from `lo` to `hi` (local), placed by `transform` (a function local → world,
        which may mirror). `parts`: optional per-side values for a 'part' attribute, keyed -x +x -y +y -z +z.
        Each side's UV runs 0…1 over that side (the +y side: u along x, v up z)."""
        span = [(lo[i], hi[i]) for i in range(3)]
        local = [tuple(span[i][c[i]] for i in range(3)) for c in self.CORNERS]
        world = [transform(p) for p in local] if transform else local
        mirrored = False
        if transform:
            o, ex, ey, ez = (Vector(world[0]), Vector(world[1]), Vector(world[3]), Vector(world[4]))
            mirrored = (ex - o).cross(ey - o).dot(ez - o) < 0
        base = len(self.vertices)
        self.vertices.extend(world)
        for key, side in self.SIDES.items():
            indices, uv = tuple(base + i for i in side), self.UV
            if mirrored:
                indices, uv = indices[::-1], uv[::-1]
            self.faces.append(indices)
            self.uvs.append(uv)
            if parts is not None:
                self.attributes.setdefault("part", []).append(parts[key])
            for key2, value in attributes.items():
                self.attributes.setdefault(key2, []).append(value)

    def build(self, name, material_=None):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        layer = mesh.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", [c for uv in self.uvs for corner in uv for c in corner])
        for key, values in self.attributes.items():
            if isinstance(values[0], (tuple, list)):
                attribute = mesh.attributes.new(key, "FLOAT_COLOR", "FACE")
                attribute.data.foreach_set("color", [c for v in values for c in (*v[:3], 1.0)])
            else:
                attribute = mesh.attributes.new(key, "FLOAT", "FACE")
                attribute.data.foreach_set("value", [float(v) for v in values])
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        if material_ is not None:
            obj.data.materials.append(material_)
        return obj


def bevel(obj, width=0.004, segments=2, angle=40):
    mod = obj.modifiers.new("bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(angle)
    mod.harden_normals = True
    return obj


def metal(name, colour, roughness=0.25):
    return material(name, colour, roughness, metallic=1.0)


def spot_light(name, location, rotation, power, colour=(1, 1, 1), angle=90, blend=0.6, radius=0.02):
    data = bpy.data.lights.new(name, "SPOT")
    data.energy = power
    data.color = colour
    data.spot_size = math.radians(angle)
    data.spot_blend = blend
    data.shadow_soft_size = radius
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    obj.rotation_euler = rotation
    bpy.context.scene.collection.objects.link(obj)
    return obj


def sun_light(name, rotation, strength, colour=(1, 1, 1), angle=0.5):
    data = bpy.data.lights.new(name, "SUN")
    data.energy = strength
    data.color = colour
    data.angle = math.radians(angle)
    obj = bpy.data.objects.new(name, data)
    obj.rotation_euler = rotation
    bpy.context.scene.collection.objects.link(obj)
    return obj


def kelvin(temperature):
    """Approximate RGB of a black body (for light colours), normalised to max 1."""
    t = temperature / 100
    red = 1.0 if t <= 66 else min(1, max(0, 329.7 * (t - 60) ** -0.1332 / 255))
    green = (min(1, max(0, (99.47 * math.log(t) - 161.12) / 255)) if t <= 66
             else min(1, max(0, 288.12 * (t - 60) ** -0.0755 / 255)))
    blue = 1.0 if t >= 66 else 0.0 if t <= 19 else min(1, max(0, (138.52 * math.log(t - 10) - 305.04) / 255))
    # sRGB-ish → linear
    return tuple(c ** 2.2 for c in (red, green, blue))


def flame_material(name="flame", strength=40.0):
    """A candle or fire flame: hot white-yellow core fading to orange at the edges and transparent at the tip,
    by height within the flame mesh (object Z, 0 at the wick, 1 at the tip)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = Shader(tree)
    coords = sh.node("ShaderNodeTexCoord").outputs["Generated"]
    _, _, z = sh.xyz(coords)
    hot = sh.blackbody(sh.add(1500.0, sh.mul(sh.math("POWER", sh.sub(1.0, z), 1.6), 1700.0)))
    fade = sh.math("POWER", sh.sub(1.0, z), 0.7)
    strength_socket = sh.mul(fade, strength)
    emission = sh.node("ShaderNodeEmission", {"Color": hot, "Strength": strength_socket})
    clear = sh.node("ShaderNodeBsdfTransparent")
    mix = sh.node("ShaderNodeMixShader", {"Fac": sh.math("POWER", fade, 0.5)})
    sh.set(mix.inputs[1], clear.outputs[0])
    sh.set(mix.inputs[2], emission.outputs[0])
    sh.output(mix.outputs[0])
    return m


def glow_material(name="glow", colour=(1.0, 0.6, 0.25), strength=3.0, falloff=4.0):
    """The soft halo an eye sees around a small flame in the dark: a sphere that glows most where you look
    straight through its middle and fades to nothing at its edge (faster the higher `falloff`). Seen by the
    camera only."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = Shader(tree)
    facing = sh.node("ShaderNodeLayerWeight", {"Blend": 0.5}).outputs["Facing"]
    core = sh.math("POWER", sh.sub(1.0, facing), falloff)
    emission = sh.node("ShaderNodeEmission", {"Color": colour, "Strength": sh.mul(core, strength)})
    clear = sh.node("ShaderNodeBsdfTransparent")
    add = sh.node("ShaderNodeAddShader")
    sh.set(add.inputs[0], clear.outputs[0])
    sh.set(add.inputs[1], emission.outputs[0])
    sh.output(add.outputs[0])
    m.cycles.emission_sampling = "NONE"
    return m


def camera_only(obj):
    for attr in ("visible_diffuse", "visible_glossy", "visible_transmission", "visible_volume_scatter",
                 "visible_shadow"):
        setattr(obj, attr, False)
    return obj


def flame_mesh(name="flame mesh", height=0.035, radius=0.006):
    """A teardrop: wide near the wick, pointed at the top."""
    profile = [(0.0, 0.0)]
    for i in range(1, 16):
        t = i / 16
        profile.append((radius * 2.54 * t ** 0.45 * (1 - t) ** 1.1 + 1e-4, height * t))
    profile.append((0.0, height))
    return lathe_mesh(name, profile, 16)


class Candles:
    """Lit candles sharing their meshes and materials: ivory wax with a rounded lip and a shallow melt pool, a
    wick, a flame, the halo an eye sees round a flame in the dark (camera only) and a small light. With `lit`
    False they are just wax (for a render of some other light alone)."""

    def __init__(self, colour=(1.0, 0.55, 0.24), power=1.6, flame_strength=20.0, glow_strength=1.1, lit=True):
        self.colour, self.power, self.lit = colour, power, lit
        self.wax = material("candle wax", (0.74, 0.66, 0.52), 0.4, Subsurface_Weight=0.6, Subsurface_Scale=0.015)
        self.wick = material("wick", (0.02, 0.016, 0.012), 0.85)
        self.flame = flame_material("candle flame", flame_strength)
        self.flame.cycles.emission_sampling = "NONE"  # the point light does the lighting
        self.glow = glow_material("candle glow", (1.0, 0.55, 0.22), glow_strength, falloff=7.0)
        self.flame_mesh = flame_mesh("candle flame", 0.04, 0.008)
        self.wick_mesh = lathe_mesh("wick", [(0.0, 0.0), (0.0009, 0.0), (0.0009, 0.009), (0.0, 0.0095)], 8)
        sphere("candle glow template", (0, 0, 0), 0.045, None, 16)
        self.glow_mesh = bpy.context.object.data
        bpy.data.objects.remove(bpy.context.object)
        self.bodies = {}
        self.count = 0

    def body(self, height, radius):
        key = (round(height, 3), round(radius, 4))
        if key not in self.bodies:
            h, r = key
            self.bodies[key] = lathe_mesh(f"candle {h} {r}", [
                (0.0, 0.0), (r, 0.0), (r, h - 0.006), (r * 0.96, h - 0.002), (r * 0.86, h), (r * 0.62, h - 0.002),
                (r * 0.3, h - 0.004), (0.0, h - 0.0045)], 24)
        return self.bodies[key]

    def candle(self, name, base, height=0.18, radius=0.012, parent=None, power=None):
        """A candle standing at `base` (in `parent`'s space if given). Returns its objects."""
        x, y, z = base
        top = z + height
        parts = [instance(name, self.body(height, radius), base, material_=self.wax),
                 instance(name + " wick", self.wick_mesh, (x, y, top - 0.005), material_=self.wick)]
        if self.lit:
            parts.append(instance(name + " flame", self.flame_mesh, (x, y, top + 0.002), material_=self.flame))
            parts.append(camera_only(instance(name + " glow", self.glow_mesh, (x, y, top + 0.024),
                                              material_=self.glow)))
            parts.append(point_light(name + " light", (x, y, top + 0.02), self.power if power is None else power,
                                     self.colour, 0.008))
        if parent is not None:
            for part in parts:
                part.parent = parent
        self.count += 1
        return parts


def _holder(name, location, rotation_z):
    root = bpy.data.objects.new(name, None)
    root.location = location
    root.rotation_euler = (0, 0, rotation_z)
    bpy.context.scene.collection.objects.link(root)
    return root


def _adopt(root, objects):
    for obj in objects:
        obj.parent = root


_fixture_meshes = {}


def _fixture_mesh(name, profile, segments=20):
    if name not in _fixture_meshes:
        _fixture_meshes[name] = lathe_mesh(name, profile, segments)
    return _fixture_meshes[name]


def _cup(candles, root, name, at, metal_, height, radius=0.012):
    """A drip pan and a candle cup at `at` (local to `root`), with a candle standing in it."""
    x, y, z = at
    pan = _fixture_mesh("drip pan", [(0.0, 0.0), (0.038, 0.004), (0.042, 0.009), (0.036, 0.008), (0.0, 0.006)])
    cup = _fixture_mesh("candle cup", [(0.0, 0.0), (0.014, 0.0), (0.012, 0.01), (0.017, 0.02), (0.018, 0.032),
                                       (0.0, 0.03)])
    _adopt(root, [instance(name + " pan", pan, (x, y, z), material_=metal_),
                  instance(name + " cup", cup, (x, y, z + 0.006), material_=metal_)])
    candles.candle(name + " candle", (x, y, z + 0.032), height, radius, parent=root)


def candle_sconce(candles, name, location, rotation_z, metal_, arms=3, reach=0.15):
    """A brass wall sconce: an oval back plate, a boss, and `arms` curving arms (2: a pair either side; 3: the
    same with a taller one in the middle) each holding a candle. Local +Y points out of the wall."""
    root = _holder(name, location, rotation_z)
    plate = _fixture_mesh("sconce plate", [(0.0, 0.0), (0.05, 0.0), (0.056, 0.008), (0.05, 0.016), (0.02, 0.02),
                                           (0.0, 0.021)], 28)
    back = instance(name + " plate", plate, (0, 0, -0.02), (-math.pi / 2, 0, 0), (1.0, 1.9, 1.0), metal_)
    boss = _fixture_mesh("sconce boss", [(0.0, -0.05), (0.008, -0.045), (0.012, -0.03), (0.022, -0.012),
                                         (0.024, 0.0), (0.016, 0.014), (0.0, 0.02)], 20)
    parts = [back, instance(name + " boss", boss, (0, 0.075, -0.02), material_=metal_),
             tube(name + " stem", [(0, 0.01, -0.02), (0, 0.04, -0.035), (0, 0.075, -0.02)], 0.007, metal_)]
    for side in (-1, 1):
        tip = (side * reach, 0.1, 0.06)
        parts.append(tube(f"{name} arm {side}", [(0, 0.075, -0.02), (side * reach * 0.45, 0.095, -0.05),
                                                 (side * reach * 0.9, 0.1, -0.015), tip], 0.0055, metal_))
        _cup(candles, root, f"{name} {side}", (tip[0], tip[1], tip[2]), metal_, 0.16)
    if arms == 3:
        tip = (0.0, 0.1, 0.13)
        parts.append(tube(name + " arm 0", [(0, 0.075, -0.02), (0, 0.105, 0.04), tip], 0.0055, metal_))
        _cup(candles, root, name + " 0", tip, metal_, 0.2)
    _adopt(root, parts)
    return root


def candelabrum(candles, name, location, metal_, arms=3, height=0.4, reach=0.16):
    """A standing brass candelabrum: turned base and stem, a candle on top and `arms` − 1 on curved branches."""
    root = _holder(name, location, 0)
    base = _fixture_mesh("candelabrum base", [(0.0, 0.0), (0.075, 0.0), (0.075, 0.01), (0.06, 0.02), (0.03, 0.04),
                                              (0.018, 0.07), (0.0, 0.07)], 28)
    stem = _fixture_mesh(f"candelabrum stem {height}", [
        (0.012, 0.0), (0.02, 0.02 * height / 0.4), (0.011, 0.12 * height / 0.4), (0.016, 0.22 * height / 0.4),
        (0.01, 0.3 * height / 0.4), (0.018, 0.33 * height / 0.4), (0.0, 0.34 * height / 0.4)], 20)
    top = 0.07 + 0.34 * height / 0.4
    parts = [instance(name + " base", base, (0, 0, 0), material_=metal_),
             instance(name + " stem", stem, (0, 0, 0.07), material_=metal_)]
    _adopt(root, parts)
    _cup(candles, root, name + " 0", (0, 0, top), metal_, 0.2)
    branches = arms - 1
    for i in range(branches):
        a = 2 * math.pi * i / branches
        cx, cy = math.cos(a), math.sin(a)
        start, tip = top - 0.08, top - 0.02
        arm = tube(f"{name} arm {i}", [(0, 0, start), (cx * reach * 0.5, cy * reach * 0.5, start - 0.03),
                                       (cx * reach * 0.95, cy * reach * 0.95, start + 0.01),
                                       (cx * reach, cy * reach, tip)], 0.006, metal_)
        _adopt(root, [arm])
        _cup(candles, root, f"{name} {i + 1}", (cx * reach, cy * reach, tip), metal_, 0.17)
    return root


def tube(name, points, radius, material_=None):
    """A round rod along a smooth curve through `points` (a candle arm, a rail)."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 3
    curve.resolution_u = 10
    curve.use_fill_caps = True
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for point, co in zip(spline.bezier_points, points):
        point.co = co
        point.handle_left_type = point.handle_right_type = "AUTO"
    obj = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(obj)
    if material_ is not None:
        curve.materials.append(material_)
    return obj


def merged_mesh(name, objects):
    """One mesh made of `objects` (modifiers applied, each part keeping its material), which are removed: a thing
    built from parts that the scene then places many times with `instance`."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    mesh = joined.data
    mesh.name = name
    bpy.data.objects.remove(joined)
    return mesh


def star_ceiling(name="star ceiling", scale=1.0, strength=1.0, milky_way=True):
    """A fibre-optic star ceiling for a flat panel whose object coordinates are metres: black fabric with three
    sizes of fibre, each with its own spread of colour temperature, and a faint Milky Way of fine fibres. `scale`
    grows the fibres and their spacing for a ceiling further away (1: about 2.4 m above the eyes)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    tree.nodes.clear()
    sh = Shader(tree)
    position = sh.node("ShaderNodeTexCoord").outputs["Object"]
    x, y, _ = sh.xyz(position)
    flat = sh.combine(x, y, 0.0)
    s = scale
    layers = [
        # cells per metre, fraction lit, core radius (m), peak, halo
        # (≥ ~2 px across in the final image, so they stay steady as the headset resamples them)
        (2.0 / s, 0.5, 0.0034 * s, 20.0, 0.004 * s),     # the bright ones, ~2 per m² at scale 1
        (4.0 / s, 0.65, 0.0026 * s, 6.0, 0.003 * s),     # ~10 per m²
        (8.0 / s, 0.7, 0.002 * s, 2.2, 0.0),             # the faint ones, ~45 per m²
    ]
    light = stars(sh, flat, layers)
    if milky_way:  # a soft band of fine fibres across the ceiling, broken up by dust lanes
        along = sh.add(sh.mul(x, math.cos(math.radians(58))), sh.mul(y, math.sin(math.radians(58))))
        across = sh.sub(sh.mul(y, math.cos(math.radians(58))), sh.mul(x, math.sin(math.radians(58))))
        wobble = sh.mul(sh.sub(sh.noise(sh.combine(sh.div(along, s), 0.0, 0.0), 0.35, 2.0), 0.5), 1.6 * s)
        offset = sh.add(across, wobble)
        width = 0.75 * s
        band = sh.math("EXPONENT", sh.mul(sh.div(sh.mul(offset, offset), width * width), -1.0))
        dust = sh.math("GREATER_THAN", sh.noise(flat, 0.9 / s, 6.0, 0.6), 0.42)
        milky = stars(sh, flat, [(20.0 / s, 1.0, 0.0016 * s, 2.5, 0.0)])
        density = sh.mul(band, sh.add(0.25, sh.mul(dust, 0.75)))
        milky_masked = sh.scale_colour(milky, sh.math("GREATER_THAN", sh.mul(density, sh.noise(flat, 18.0 / s,
                                                                                               1.0)), 0.28))
        glow = sh.scale_colour(sh.combine(0.55, 0.6, 1.0),
                               sh.mul(sh.mul(band, sh.noise(flat, 1.6 / s, 5.0, 0.65)), 0.012))
        light = sh.mix(1.0, sh.mix(1.0, light, milky_masked, "ADD"), glow, "ADD")
    emission = sh.node("ShaderNodeEmission", {"Color": light, "Strength": strength})
    fabric = sh.node("ShaderNodeBsdfPrincipled", {"Base Color": (0.006, 0.006, 0.008), "Roughness": 0.9,
                                                  "Sheen Weight": 0.4, "Sheen Roughness": 0.4})
    both = sh.node("ShaderNodeAddShader")
    sh.set(both.inputs[0], fabric.outputs[0])
    sh.set(both.inputs[1], emission.outputs[0])
    sh.output(both.outputs[0])
    return m


def night_sky(scene, strength=1.0, milky_way=(0.32, -0.55, 0.77), clouds=0.0, moon=None, horizon=(0.006, 0.010,
                                                                                                     0.024),
              star_brightness=1.0):
    """A starry night as the world: graded deep blue, three magnitudes of stars, the Milky Way (glow, fine
    stars and dark dust lanes) along the great circle whose pole is `milky_way`, optional thin clouds silvered
    by the moon (`clouds`: 0…1 cover) and a moon (direction) with its halo."""
    world = bpy.data.worlds.new("night")
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    sh = Shader(tree)
    direction = sh.vec("NORMALIZE", sh.node("ShaderNodeTexCoord").outputs["Generated"])
    _, _, up = sh.xyz(direction)
    height = sh.math("MAXIMUM", up, 0.0)
    gradient = sh.math("POWER", sh.sub(1.0, height), 3.0)
    base = sh.mix(gradient, (0.0006, 0.0011, 0.0035), horizon)
    b = star_brightness
    star_field = stars(sh, direction, [
        (7.0, 0.8, 0.0016, 30.0 * b, 0.004),
        (13.0, 0.8, 0.0012, 9.0 * b, 0.0),
        (28.0, 0.75, 0.0009, 3.0 * b, 0.0),
    ], sky=True)
    pole = sh.vec("NORMALIZE", milky_way)
    offset = sh.vec("DOT_PRODUCT", direction, pole)
    wobble = sh.mul(sh.sub(sh.noise(direction, 2.2, 3.0), 0.5), 0.25)
    offset = sh.add(offset, wobble)
    band = sh.math("EXPONENT", sh.mul(sh.div(sh.mul(offset, offset), 0.2 * 0.2), -1.0))
    core = sh.math("EXPONENT", sh.mul(sh.div(sh.mul(offset, offset), 0.07 * 0.07), -1.0))
    dust = sh.remap(sh.noise(direction, 5.0, 8.0, 0.62), 0.45, 0.62)
    dust = sh.sub(1.0, sh.mul(dust, sh.mul(core, 0.85)))
    nebula = sh.mul(sh.mul(band, sh.add(0.4, sh.noise(direction, 9.0, 6.0, 0.6))), dust)
    glow = sh.scale_colour(sh.mix(core, (0.55, 0.62, 1.0), (1.0, 0.85, 0.65)), sh.mul(nebula, 0.02))
    fine = stars(sh, direction, [(70.0, 1.0, 0.0006, 1.6, 0.0)], sky=True)
    fine = sh.scale_colour(fine, sh.mul(sh.math("GREATER_THAN", sh.mul(nebula, sh.noise(direction, 60.0, 1.0)),
                                                0.28), dust))
    sky = sh.mix(1.0, sh.mix(1.0, sh.mix(1.0, base, star_field, "ADD"), glow, "ADD"), fine, "ADD")
    if moon is not None:
        moon_dir = sh.vec("NORMALIZE", moon)
        cos_angle = sh.vec("DOT_PRODUCT", direction, moon_dir)
        angle = sh.math("ARCCOSINE", sh.math("MINIMUM", cos_angle, 1.0))
        disc = sh.math("LESS_THAN", angle, math.radians(0.55))
        halo = sh.mul(sh.math("EXPONENT", sh.mul(angle, -9.0)), 0.06)
        moonlight = sh.scale_colour(sh.combine(0.75, 0.82, 1.0), sh.add(sh.mul(disc, 6.0), halo))
        sky = sh.mix(1.0, sky, moonlight, "ADD")
    if clouds > 0:
        cloud_pos = sh.vec("MULTIPLY", direction, (1.0, 1.0, 3.0))
        shape = sh.noise(cloud_pos, 2.4, 10.0, 0.58)
        cover = sh.remap(shape, 0.62 - 0.2 * clouds, 0.78 - 0.1 * clouds, smooth=True)
        cover = sh.mul(cover, sh.math("SMOOTH_MIN", sh.mul(height, 6.0), 1.0, 0.3))
        lit = sh.add(0.25, sh.mul(sh.noise(cloud_pos, 7.0, 6.0, 0.5), 0.75))
        cloud_colour = sh.scale_colour(sh.combine(0.020, 0.024, 0.036), lit)
        sky = sh.mix(cover, sky, cloud_colour)
    background = sh.node("ShaderNodeBackground", {"Color": sky, "Strength": strength})
    out = sh.node("ShaderNodeOutputWorld")
    sh.set(out.inputs["Surface"], background.outputs[0])
    scene.world = world
    return world


# ---------------------------------------------------------------------------------------------------------
# Rendering


def use_gpu(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("METAL", "NONE"):
        try:
            prefs.compute_device_type = kind
            break
        except TypeError:
            continue
    prefs.get_devices()
    for device in prefs.devices:
        device.use = True
    scene.cycles.device = "GPU" if prefs.compute_device_type != "NONE" else "CPU"


def stereo_camera(scene):
    """Omni-directional stereo: every column of the 360° image is seen from where that eye would be when you
    turn your head to look that way. Interocular distance fades out looking straight up or down."""
    cam = bpy.data.cameras.new("viewer")
    cam.type = "PANO"
    cam.panorama_type = "EQUIRECTANGULAR"
    cam.clip_start = 0.02
    cam.clip_end = 500
    cam.stereo.convergence_mode = "PARALLEL"
    cam.stereo.interocular_distance = INTEROCULAR
    cam.stereo.use_spherical_stereo = True
    cam.stereo.use_pole_merge = True
    cam.stereo.pole_merge_angle_from = math.radians(55)
    cam.stereo.pole_merge_angle_to = math.radians(80)
    obj = bpy.data.objects.new("viewer", cam)
    obj.rotation_euler = (math.pi / 2, 0, 0)  # look along +Y
    scene.collection.objects.link(obj)
    scene.camera = obj
    scene.render.use_multiview = True
    scene.render.views_format = "STEREO_3D"
    scene.render.image_settings.views_format = "INDIVIDUAL"


def render(scene, name, width=10240, samples=1024, preview_width=3072, preview_samples=128, exposure=0.0,
           look="AgX - Medium High Contrast", glare=None, view="AgX", prefix="", atlas=True, add=None):
    """Renders `scene` as a stereo 360° pair and writes the headset's cube atlases. `glare`: optional
    (type, threshold, size) for the compositor's glare (bloom around bright points, like an eye sees).
    `view`: the view transform; "Standard" keeps light linear (no tone curve), for images the headset adds
    together. `prefix`: put before the atlases' names (left.jpg → <prefix>left.jpg), for a second set.
    `atlas=False` keeps only the rendered pair (in build/), for another render to `add`: the name it was
    rendered as (name_prefix), whose pair is added in linear light before the atlases are made."""
    opts = options()
    preview = opts["preview"]
    width = opts["width"] or (preview_width if preview else width)
    samples = opts["samples"] or (preview_samples if preview else samples)

    use_gpu(scene)
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.samples = samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.004 if not preview else 0.02
    # Don't let a pixel stop early just because its first rays missed something small and bright (a star, a
    # candle flame, gilt lettering).
    cycles.adaptive_min_samples = min(samples, 96)
    cycles.use_denoising = opts["denoise"]
    cycles.denoiser = "OPENIMAGEDENOISE"
    cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    cycles.denoising_prefilter = "ACCURATE"
    cycles.max_bounces = 12
    cycles.diffuse_bounces = 6
    cycles.glossy_bounces = 6
    cycles.transparent_max_bounces = 16
    cycles.caustics_reflective = False
    cycles.caustics_refractive = False
    cycles.blur_glossy = 0.5
    cycles.use_light_tree = True
    scene.render.resolution_x = width
    scene.render.resolution_y = width // 2
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = view
    scene.view_settings.look = look if view == "AgX" else "None"
    scene.view_settings.exposure = exposure
    scene.render.dither_intensity = 0.0  # we dither once, when the 16-bit image becomes 8-bit
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "16"
    scene.render.image_settings.compression = 15
    if glare:
        add_glare(scene, *glare)
    stereo_camera(scene)

    os.makedirs(WORK, exist_ok=True)
    crop = opts["crop"]
    if crop:
        scene.render.use_border = True
        scene.render.use_crop_to_border = True
        (scene.render.border_min_x, scene.render.border_max_x,
         scene.render.border_min_y, scene.render.border_max_y) = crop
    tag = name + ("_" + prefix.rstrip("_") if prefix else "")
    base = os.path.join(WORK, tag + ("_crop" if crop else "_preview" if preview else ""))
    scene.render.filepath = base
    started = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"Rendered {tag} at {width}×{width // 2} per eye, {samples} samples, in {time.time() - started:.0f} s")
    if crop or not atlas:
        print(f"Wrote {base}_L.png and _R.png")
        return

    out_dir = os.path.join(WORK if preview else ASSETS, name if not preview else name + "_preview")
    os.makedirs(out_dir, exist_ok=True)
    face = width // 4
    for eye, suffix in (("left", "_L"), ("right", "_R")):
        source = base + suffix + ".png"
        extra = None
        if add:
            extra = os.path.join(WORK, add + ("_preview" if preview else "") + suffix + ".png")
            if not os.path.exists(extra):
                raise SystemExit(f"{extra} is missing: render it first")
        cube_atlas(source, os.path.join(out_dir, prefix + eye + ".jpg"), face, extra)
    print(f"Wrote {out_dir} ({prefix}left/right, faces {face}×{face}{', with ' + add if add else ''})")


def add_glare(scene, kind, threshold, size):
    scene.use_nodes = True
    tree = scene.node_tree if hasattr(scene, "node_tree") and scene.node_tree else None
    if tree is None:  # Blender 5: compositing is a node group
        tree = bpy.data.node_groups.new("Compositing", "CompositorNodeTree")
        scene.compositing_node_group = tree
        inp = tree.nodes.new("CompositorNodeRLayers")
        out = tree.nodes.new("NodeGroupOutput")
        tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    else:
        inp = tree.nodes.get("Render Layers") or tree.nodes.new("CompositorNodeRLayers")
        out = tree.nodes.get("Composite") or tree.nodes.new("CompositorNodeComposite")
    glare = tree.nodes.new("CompositorNodeGlare")
    for attr, value in (("glare_type", kind), ("quality", "HIGH"), ("threshold", threshold), ("size", size)):
        if hasattr(glare, attr):
            setattr(glare, attr, value)
        elif attr.capitalize() in glare.inputs:
            glare.inputs[attr.capitalize()].default_value = value
    for socket_name, value in (("Type", kind), ("Quality", "High"), ("Threshold", threshold), ("Size", size)):
        if socket_name in glare.inputs:
            try:
                glare.inputs[socket_name].default_value = value
            except (TypeError, ValueError):
                pass
    tree.links.new(inp.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], out.inputs[0])


# ---------------------------------------------------------------------------------------------------------
# 360° image → cube atlas


def _bilinear(image, u, v):
    """Samples `image` (rows top-first) at pixel coordinates; wraps horizontally, clamps vertically."""
    h, w = image.shape[:2]
    x0 = np.floor(u).astype(np.int64)
    y0 = np.floor(v).astype(np.int64)
    fx = (u - x0)[..., None]
    fy = (v - y0)[..., None]
    x1 = (x0 + 1) % w
    x0 = x0 % w
    y1 = np.clip(y0 + 1, 0, h - 1)
    y0 = np.clip(y0, 0, h - 1)
    top = image[y0, x0] * (1 - fx) + image[y0, x1] * fx
    bottom = image[y1, x0] * (1 - fx) + image[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _face_directions(face_index, s, t):
    """OpenGL cube-map face (s, t in −1…1) → direction, in OpenXR axes (x right, y up, −z forward)."""
    one = np.ones_like(s)
    return {
        0: (one, -t, -s),
        1: (-one, -t, s),
        2: (s, one, t),
        3: (s, -one, -t),
        4: (s, -t, one),
        5: (-s, -t, -one),
    }[face_index]


def _to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def cube_atlas(source, destination, face, add=None):
    """`add`: another 360° image of the same size, added to `source` in linear light (both are sRGB)."""
    pixels = oiio.ImageBuf(source).get_pixels(oiio.FLOAT)[..., :3]
    if add:
        extra = oiio.ImageBuf(add).get_pixels(oiio.FLOAT)[..., :3]
        if extra.shape != pixels.shape:
            raise SystemExit(f"{add} is {extra.shape[1]}×{extra.shape[0]}, {source} {pixels.shape[1]}×{pixels.shape[0]}")
        pixels = _to_srgb(_to_linear(pixels) + _to_linear(extra)).astype(np.float32)
    h, w = pixels.shape[:2]
    atlas = np.zeros((2 * face, 3 * face, 3), np.float32)
    rng = np.random.default_rng(1)
    for index in range(6):
        # 3×3 samples per texel: near the poles the 360° image is stretched sideways, so one sample would alias.
        samples = 3 if index in (2, 3) else 2
        total = np.zeros((face, face, 3), np.float32)
        for oy in range(samples):
            for ox in range(samples):
                s = (np.arange(face, dtype=np.float32) + (ox + 0.5) / samples) / face * 2 - 1
                t = (np.arange(face, dtype=np.float32) + (oy + 0.5) / samples) / face * 2 - 1
                s, t = np.meshgrid(s, t)
                x, y, z = _face_directions(index, s, t)
                longitude = np.arctan2(x, -z)
                latitude = np.arctan2(y, np.hypot(x, z))
                u = (0.5 + longitude / (2 * np.pi)) * w - 0.5
                v = (0.5 - latitude / np.pi) * h - 0.5
                total += _bilinear(pixels, u, v)
        row, column = divmod(index, 3)
        atlas[row * face:(row + 1) * face, column * face:(column + 1) * face] = total / (samples * samples)
    # 16-bit → 8-bit with triangular dither, so dark gradients don't band.
    noise = rng.random(atlas.shape, dtype=np.float32) - rng.random(atlas.shape, dtype=np.float32)
    quantised = np.clip(np.floor(atlas * 255 + 0.5 + noise), 0, 255).astype(np.uint8)
    spec = oiio.ImageSpec(3 * face, 2 * face, 3, oiio.UINT8)
    spec.attribute("Compression", "jpeg:95")
    spec.attribute("jpeg:subsampling", "4:4:4")
    output = oiio.ImageOutput.create(destination)
    output.open(destination, spec)
    output.write_image(quantised)
    output.close()
