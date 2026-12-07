"""The shots filmed inside the rooms: the opening (Starry), the Cinema, the Library, the Great hall, and the
breakdown's passes (in the Great hall).

    blender -b --factory-startup -P room.py -- <shot> [options]

    <shot>              opening | cinema | library | great_hall | breakdown
    --pass P            breakdown only: lit (default), clay or wire
    --first A --last B  render only frames A…B (default: the whole shot; frames already rendered are kept)
    --test 1,96,192     render these frames as stills into build/tests/ and print each one's time
    --scale S           test stills at S × the frame size (e.g. 0.5)
    --samples N         override the sample count (tests)
    --layout            tests in Workbench (seconds a frame), to block out the camera
    --no-screens        without the floating screens (product.py renders them as a layer over the room)

Every room is built by its own script in quest/environments (see stage.load_room).
"""
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shots  # noqa: E402
import stage  # noqa: E402
from stage import common  # noqa: E402

r = math.radians


def find_material(*names):
    for m in bpy.data.materials:
        if any(m.name == n or m.name.startswith(n + ".") for n in names):
            return m
    return None


def emission_node(m):
    return next(n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeEmission")


def fade(frames, a, b, start, end, smooth=True):
    """Per-frame values going from a (before frame `start`) to b (after `end`), frames counted from 1."""
    values = []
    for f in range(1, frames + 1):
        t = min(max((f - start) / max(end - start, 1), 0.0), 1.0)
        if smooth:
            t = t * t * (3 - 2 * t)
        values.append(a + (b - a) * t)
    return values


def scale_emission(m, values, label):
    """Multiplies a material's emission strength by a per-frame curve."""
    tree = m.node_tree
    socket = emission_node(m).inputs["Strength"]
    sh = common.Shader(tree)
    curve = stage.value_node(tree, label, values)
    source = socket.links[0].from_socket if socket.is_linked else socket.default_value
    sh.set(socket, sh.mul(source, curve))


# ---------------------------------------------------------------------------------------------------------
# The opening: black, one star, the sky spreads out from it, and the camera tilts down into Starry


# The opening's timing (frames): the first star, the sky spreading from it, the tilt down into the room (level
# by about frame 150), the room's lights. The screens appear in their own layer (product.py) at frame 133,
# with "So I built Quest Display".
STAR = (6, 24)
SKY = (24, 104)
TILT = (66, 236)
ROOM_UP = (90, 150)
SCREENS = True       # --no-screens: the room alone (the screens are rendered as their own layer)


def opening():
    frames = shots.SHOTS["opening"]
    scene, asked = stage.load_room("starry")
    exposure = asked["exposure"]
    hero = (0.35, -0.35)                        # the first star, on the ceiling (room metres)
    sky = find_material("star ceiling")
    tree = sky.node_tree
    sh = common.Shader(tree)
    emission = emission_node(sky)
    light = emission.inputs["Color"].links[0].from_socket
    x, y, _ = sh.xyz(sh.node("ShaderNodeTexCoord").outputs["Object"])
    d = sh.math("SQRT", sh.add(sh.mul(sh.sub(x, hero[0]), sh.sub(x, hero[0])),
                               sh.mul(sh.sub(y, hero[1]), sh.sub(y, hero[1]))))
    # The sky spreads outwards from the first star: everything within `reach` of it is lit, with a soft edge.
    # (slowly at first, then faster: it fills the frame by about frame 118, the whole ceiling by 170)
    reach = stage.value_node(tree, "reach", [-0.3 + 7.3 * min(max((f - SKY[0]) / (SKY[1] - SKY[0]), 0.0), 1.0) ** 2
                                             for f in range(1, frames + 1)])
    shown = sh.remap(sh.sub(reach, d), 0.0, 0.6, smooth=True)
    # The first star: a brighter fibre of the same kind (sharp core, faint halo), alone at first.
    radius = 0.0042
    core = sh.math("EXPONENT", sh.mul(sh.div(sh.mul(d, d), radius * radius), -1.0))
    halo = sh.math("EXPONENT", sh.mul(sh.div(d, radius * 5), -1.0))
    star = sh.scale_colour(sh.blackbody(6800.0), sh.mul(sh.add(core, sh.mul(halo, 0.012)), 34.0))
    star_on = stage.value_node(tree, "first star", fade(frames, 0.0, 1.0, *STAR))
    lit = sh.mix(1.0, sh.scale_colour(light, shown), sh.scale_colour(star, star_on), "ADD")
    sh.set(emission.inputs["Color"], lit)

    # The room's own light (the wall wash, the line along the plinths) comes up as the camera tilts down.
    room_up = fade(frames, 0.0, 1.0, *ROOM_UP)
    for o in scene.objects:
        if o.type == "LIGHT":
            data = o.data
            base = data.energy
            for f, v in enumerate(room_up, start=1):
                data.energy = base * v
                data.keyframe_insert("energy", frame=f)
    led = find_material("warm led")
    if led is not None:
        scale_emission(led, room_up, "room up")

    if SCREENS:
        objs = stage.screens(exposure, level=1.1)
        on = fade(frames, 0.0, 1.0, 150, 196)
        for m in {o.active_material for o in objs}:
            scale_emission(m, on, "screens on")

    # Looking up at the first star until it has filled the sky, then tilting down into the room to the screens.
    head = Vector((0.0, -1.35, 0.12))
    up = Vector((hero[0], hero[1], 2.35))
    path = [head, head + Vector((0, -0.35, 0.05)), head + Vector((0, -0.85, 0.13))]
    looks = [up, Vector((0.2, 1.6, 1.75)), Vector((0.05, 3.0, 0.3)), Vector((0.0, 3.0, 0.05)), Vector((0.0, 3.0, 0.0))]
    stage.camera_path(scene, frames, path, looks, lens=30.0, ease_amount=0.85, begin=TILT[0], finish=TILT[1])
    return scene, asked, {"exposure": exposure, "samples": 512}


# ---------------------------------------------------------------------------------------------------------
# The Cinema: down the left aisle towards the big screen, past the candle sconces


def cinema():
    frames = shots.SHOTS["cinema"]
    scene, asked = stage.load_room("cinema")
    # One pass for film: the Cinema renders its sky separately for the headset; here it shines in the room,
    # at the strength that shows it as Starry does (Starry: strength 1 at exposure 0.6).
    exposure = 1.6
    stars = find_material("stars")
    if stars is not None:
        emission_node(stars).inputs["Strength"].default_value = 2 ** (0.6 - exposure)
    # The main screen on the big screen, as the theater puts it, lighting the room.
    screen = bpy.data.objects.get("screen")
    mesh = screen.data
    uv = mesh.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    mesh.materials.clear()
    mesh.materials.append(stage.screen_material("big screen", os.path.join(stage.DESKTOPS, "main.png"), 0.85,
                                                exposure, lights_room=True))
    stage.flicker(scene)
    x = -8.05
    path = [Vector((x, -4.2, 1.6)), Vector((x + 0.1, -0.6, 0.55)), Vector((x + 0.3, 3.0, -0.75))]
    looks = [Vector((-2.0, 12.8, 0.6)), Vector((-1.0, 12.8, 0.0)), Vector((-0.3, 12.8, -0.4))]
    stage.camera_path(scene, frames, path, looks, lens=26.0, fstop=5.6, ease_amount=0.35)
    return scene, asked, {"exposure": exposure, "view": "Standard", "samples": 768}


# ---------------------------------------------------------------------------------------------------------
# The Library: past the fire, rising to look over the screens at the reading table and its candelabra


def library():
    frames = shots.SHOTS["library"]
    scene, asked = stage.load_room("library")
    exposure = asked["exposure"]
    stage.hearth_fire(scene, frames)       # a volumetric fire in place of the room's flame cards
    stage.flicker(scene)
    if SCREENS:
        stage.screens(exposure, level=1.0)
    path = [Vector((-1.85, -0.95, -0.55)), Vector((-2.75, -0.35, 0.25)), Vector((-1.6, -1.45, 1.5))]
    looks = [Vector((-4.85, 1.0, -0.9)), Vector((-3.0, 3.6, -0.5)), Vector((0.15, 4.6, -0.3))]
    stage.camera_path(scene, frames, path, looks, lens=27.0, fstop=4.0, ease_amount=0.4)
    return scene, asked, {"exposure": exposure, "samples": 512}


# ---------------------------------------------------------------------------------------------------------
# The Great hall: behind the viewer, then rising up through the floating candles


def great_hall(camera=True, screens=True):
    frames = shots.SHOTS["great_hall"]
    scene, asked = stage.load_room("great_hall")
    exposure = asked["exposure"]
    stage.flicker(scene)
    if screens and SCREENS:
        stage.screens(exposure, level=1.0)
    if camera:
        path = [Vector((0.0, -2.7, 0.0)), Vector((0.2, -3.6, 2.6)), Vector((0.4, -4.4, 5.0))]
        looks = [Vector((0.0, 8.0, 1.0)), Vector((0.0, 6.5, 0.5)), Vector((0.0, 5.0, -0.2))]
        stage.camera_path(scene, frames, path, looks, lens=[24.0, 25.0, 27.0], fstop=5.6,
                          focus=[Vector((0, 1.5, 0.1))], ease_amount=0.45)
    return scene, asked, {"exposure": exposure, "samples": 512}


# ---------------------------------------------------------------------------------------------------------
# The breakdown: one move across the Great hall, rendered four ways


def breakdown(kind):
    """The room as it was built: wire (its triangles), clay (its shapes under its own lights), then the lit
    frames (whose albedo is the "textures" pass). No screens: this is about the room."""
    frames = shots.SHOTS["breakdown"]
    scene, asked, settings = great_hall(camera=False, screens=False)
    path = [Vector((4.9, -10.5, 5.7)), Vector((4.3, -7.3, 5.1)), Vector((3.5, -4.2, 4.5))]
    looks = [Vector((-0.8, 15.0, 1.9)), Vector((-0.6, 15.5, 1.7)), Vector((-0.4, 16.0, 1.5))]
    stage.camera_path(scene, frames, path, looks, lens=30.0, ease_amount=0.0)
    if kind in ("clay", "wire"):
        for o in scene.objects:
            m = o.active_material
            if o.type == "MESH" and m is not None and (m.name.startswith("candle glow")
                                                       or (kind == "clay" and m.name.startswith("leaded glass"))):
                o.hide_render = True        # the halos (and, in clay, the window glass, to let the moon in)
        world = bpy.data.worlds.new("plain")
        world.use_nodes = True
        world.node_tree.nodes["Background"].inputs["Color"].default_value = (
            (0.004, 0.005, 0.008, 1) if kind == "clay" else (0, 0, 0, 1))
        scene.world = world
    if kind == "clay":
        scene.view_layers[0].material_override = common.material("clay", (0.62, 0.6, 0.57), 0.6)
        settings.update(samples=256)
    elif kind == "wire":
        m = bpy.data.materials.new("wire")
        m.use_nodes = True
        tree = m.node_tree
        tree.nodes.clear()
        sh = common.Shader(tree)
        edge = sh.node("ShaderNodeWireframe", {"Size": 1.15}, use_pixel_size=True).outputs[0]
        colour = sh.mix(edge, (0.006, 0.008, 0.014), (0.5, 0.68, 1.0))
        emission = sh.node("ShaderNodeEmission", {"Color": colour, "Strength": 1.0})
        sh.output(emission.outputs[0])
        scene.view_layers[0].material_override = m
        for o in scene.objects:
            if o.type == "LIGHT":
                o.hide_render = True
        settings.update(samples=48, denoise=False, view="Standard", exposure=0.0, look="None")
    return scene, asked, settings


def albedo_output(scene, folder):
    """Also saves each frame's albedo (the surfaces' colours, unlit: the breakdown's "textures" pass) into
    `folder`, through the compositor, as plain sRGB."""
    os.makedirs(folder, exist_ok=True)
    scene.view_layers[0].cycles.denoising_store_passes = True
    tree = bpy.data.node_groups.new("Compositing", "CompositorNodeTree")
    scene.compositing_node_group = tree
    layers = tree.nodes.new("CompositorNodeRLayers")
    out = tree.nodes.new("NodeGroupOutput")
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    tree.links.new(layers.outputs["Image"], out.inputs[0])
    node = tree.nodes.new("CompositorNodeOutputFile")
    node.directory = folder + os.sep
    node.file_name = ""
    node.format.media_type = "IMAGE"
    node.format.file_format = "PNG"
    node.format.color_mode = "RGB"
    node.format.color_depth = "16"
    node.save_as_render = False
    if not node.file_output_items:
        node.file_output_items.new("RGBA", "")
    tree.links.new(layers.outputs["Denoising Albedo"], node.inputs[0])


def workbench(scene):
    """Solid grey and the screens' pictures, a second or so a frame: for blocking out moves (--layout)."""
    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "TEXTURE"
    scene.display.render_aa = "8"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    r = scene.render
    r.resolution_x, r.resolution_y = shots.WIDTH, shots.HEIGHT
    r.fps = shots.FPS
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"


# ---------------------------------------------------------------------------------------------------------
# The end card's sky: Starry's ceiling seen straight up, turning slowly, nothing else


def end():
    frames = shots.SHOTS["end"]
    scene, asked = stage.load_room("starry")
    for o in list(scene.objects):
        if o.name != "star panel":
            bpy.data.objects.remove(o)
    data = bpy.data.cameras.new("sky camera")
    data.lens = 26.0
    data.sensor_width = 36.0
    cam = bpy.data.objects.new("sky camera", data)
    cam.location = (0.0, 0.5, 0.0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    stage.bake(cam, "rotation_euler", [(math.pi, 0.0, r(14) * f / frames) for f in range(frames)])
    return scene, asked, {"exposure": asked["exposure"], "samples": 192, "denoise": False}


SHOTS = {"opening": opening, "cinema": cinema, "library": library, "great_hall": great_hall, "end": end}


def main():
    global SCREENS
    args = stage.argv()
    shot = args[0]
    SCREENS = "--no-screens" not in args
    kind = stage.flag("--pass", "lit")
    if shot == "breakdown":
        scene, asked, settings = breakdown(kind)
    else:
        scene, asked, settings = SHOTS[shot]()
    layout = "--layout" in args
    if layout:
        workbench(scene)
    else:
        stage.film(scene, asked, samples=stage.flag("--samples", settings.get("samples", 512), int),
                   exposure=settings.get("exposure"), view=settings.get("view"), look=settings.get("look"))
        scene.cycles.use_denoising = settings.get("denoise", True)
    layer = "" if shot != "breakdown" else kind
    if shot == "breakdown" and kind == "lit" and not layout:
        albedo_output(scene, shots.frames_dir("breakdown", "albedo") if not stage.flag("--test") else
                      os.path.join(shots.BUILD, "tests", "breakdown_albedo"))
    test = stage.flag("--test")
    if test:
        scale = stage.flag("--scale", 1.0, float)
        scene.render.resolution_percentage = int(round(scale * 100))
        folder = os.path.join(shots.BUILD, "tests")
        os.makedirs(folder, exist_ok=True)
        tag = f"{shot}{'_' + layer if layer else ''}{'_layout' if layout else ''}"
        times = []
        for f in (int(v) for v in test.split(",")):
            times.append(stage.still(scene, f, os.path.join(folder, f"{tag}_{f:04d}.png")))
            albedo = os.path.join(folder, "breakdown_albedo", "Untitled.png")   # a still's file output isn't numbered
            if os.path.exists(albedo):
                os.replace(albedo, os.path.join(folder, f"breakdown_albedo_{f:04d}.png"))
        print(f"TIMES {tag}: " + ", ".join(f"{t:.1f}" for t in times))
        return
    first, last = shots.pass_frames(kind) if shot == "breakdown" else (None, None)
    stage.render(scene, shot, stage.flag("--first", first, int), stage.flag("--last", last, int), layer)


main()
