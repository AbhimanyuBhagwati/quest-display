"""Cuts the film: the shots' frames (build/frames), the cards (build/cards) and the sound (build/audio/mix.wav,
made by audio/mix.py) into two H.264 MP4s with AAC sound, in Blender's Video Sequencer.

    blender -b --factory-startup -P edit.py -- [--cut wide|feed] [--clip headset.mp4] [--still N] [--draft]
                                                [--sound other.wav | --silent]

    --cut      only this cut (default both): wide → quest-display-16x9.mp4, feed → quest-display-4x5.mp4
    --clip     a clip from the headset for the end card (render cards.py with --clip first)
    --still N  write frame N of the edit as a PNG into build/tests/ instead of the film
    --draft    60% size, quick
    --partial  only the frames rendered so far (to watch a render in progress)
    --sound    another soundtrack (48 kHz WAV, the film's length); --silent: none

Every shot is a 1920 × 1350 frame: the wide cut shows the middle 1920 × 1080 and the feed cut the middle
1080 × 1350 (FRAMING shifts that window for a shot). Shots cross-dissolve over shots.FADE frames; the
breakdown's four passes wipe from one to the next.
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shots  # noqa: E402
import stage  # noqa: E402

CUTS = {"wide": (shots.WIDE, "quest-display-16x9.mp4"), "feed": (shots.FEED, "quest-display-4x5.mp4")}
# Shift a shot's window (pixels, +x right / +y up) in one cut.
FRAMING = {"feed": {}, "wide": {}}
# Cards: (card, shot, from, to) in frames within that shot; each fades in and out over CARD_FADE frames.
CARD_FADE = 14
CARDS = [
    ("title", "opening", 88, 178),     # with "So I built Quest Display" (audio/story.py), gone before the screens
    ("starry", "opening", 172, 236),    # gone before the dissolve to the Cinema is half way
    ("cinema", "cinema", 16, 176),
    ("library", "library", 16, 176),
    ("great_hall", "great_hall", 16, 176),
    ("wire", "breakdown", 8, 60),
    ("clay", "breakdown", 68, 120),
    ("textures", "breakdown", 128, 180),
    ("light", "breakdown", 188, 236),
    ("atlas_a", "atlas", 14, 116),
    ("atlas_b", "atlas", 138, 228),
    ("end", "end", 30, 240),
]


# The grade: how much each shot is lifted and enriched for the feed (0: as rendered). A display-space curve
# that opens the shadows and mids (the rooms are rendered dark and moody, like the headset sees them), and a
# little more colour.
GRADE = {"opening": 1.0, "cinema": 1.0, "library": 0.85, "great_hall": 1.0, "breakdown": 0.8, "atlas": 0.5,
         "end": 0.3}


def grade(strip, amount):
    if amount <= 0:
        return
    m = strip.modifiers.new(name="grade", type="CURVES")
    curve = m.curve_mapping.curves[3]
    for x, lift in ((0.06, 0.03), (0.25, 0.11), (0.5, 0.12), (0.8, 0.08)):
        curve.points.new(x, x + lift * amount)
    m.curve_mapping.update()
    strip.color_saturation = 1 + 0.18 * amount


PARTIAL = False      # --partial: cut only the frames rendered so far (the film ends where they run out)


def frames(name):
    folder = shots.frames_dir(name)
    files = [f"{f:04d}.png" for f in range(1, shots.SHOTS[name] + 1)]
    if PARTIAL:
        n = 0
        while n < len(files) and os.path.exists(os.path.join(folder, files[n])):
            n += 1
        files = files[:n]
    return folder, files


def layers_done():
    return all(os.path.exists(os.path.join(shots.frames_dir("breakdown", layer), f"{last:04d}.png"))
               for layer, _ in shots.BREAKDOWN for last in [shots.layer_frames(layer)[1]])


def image_strip(ed, name, folder, files, channel, start):
    strip = ed.strips.new_image(name=name, filepath=os.path.join(folder, files[0]), channel=channel,
                                frame_start=start, fit_method="ORIGINAL")
    for f in files[1:]:
        strip.elements.append(f)
    return strip


def key_alpha(strip, values):
    """values: [(frame, alpha), ...] in the edit's frames."""
    for frame, alpha in values:
        strip.blend_alpha = alpha
        strip.keyframe_insert("blend_alpha", frame=frame)


def fade_in(strip, start):
    strip.blend_type = "ALPHA_OVER"
    key_alpha(strip, [(start, 0.0), (start + shots.FADE, 1.0)])


def place(strip, cut, shot):
    dx, dy = FRAMING[cut].get(shot, (0, 0))
    strip.transform.offset_x = dx
    strip.transform.offset_y = dy


def cut_scene(cut, clip=None, draft=False, sound=None):
    (w, h), filename = CUTS[cut]
    scene = bpy.data.scenes.new(cut)
    r = scene.render
    r.resolution_x, r.resolution_y = w, h
    r.resolution_percentage = 60 if draft else 100   # 60%: both cuts stay even-sized for H.264
    r.fps = shots.FPS
    scene.frame_start, scene.frame_end = 1, shots.total()
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    r.dither_intensity = 1.0
    ed = scene.sequence_editor_create()

    channel = 1
    film_end = shots.total()
    for name in shots.ORDER:
        start = shots.start(name)
        if name == "breakdown":
            if PARTIAL and not layers_done():
                film_end = start + shots.FADE - 1
                break
            channel = breakdown(ed, cut, start, channel)
            continue
        folder, files = frames(name)
        if not files:
            film_end = start + shots.FADE - 1
            break
        if len(files) < shots.SHOTS[name]:
            film_end = start + len(files) - 1
        strip = image_strip(ed, name, folder, files, channel, start)
        grade(strip, GRADE[name])
        place(strip, cut, name)
        if name != shots.ORDER[0]:
            fade_in(strip, start)
        if name == shots.ORDER[-1]:   # the film ends by fading to black
            end = start + shots.SHOTS[name] - 1
            key_alpha(strip, [(end - 18, 1.0), (end, 0.0)])
        channel += 1
        if film_end < shots.total():
            break
    scene.frame_end = film_end

    if clip:
        start = shots.start("end") + 24
        movie = ed.strips.new_movie(name="headset clip", filepath=os.path.abspath(clip), channel=channel,
                                    frame_start=start, fit_method="ORIGINAL")
        cw, ch = movie.elements[0].orig_width, movie.elements[0].orig_height
        box = (820, 560, 470, 0) if cut == "wide" else (960, 600, 0, 300)   # w, h, centre x, y (from centre)
        scale = min(box[0] / cw, box[1] / ch)
        movie.transform.scale_x = movie.transform.scale_y = scale
        movie.transform.offset_x, movie.transform.offset_y = box[2], box[3]
        end = shots.start("end") + shots.SHOTS["end"] - 1
        movie.frame_final_end = min(movie.frame_final_end, end)
        movie.blend_type = "ALPHA_OVER"
        key_alpha(movie, [(start, 0.0), (start + 16, 1.0), (end - 18, 1.0), (end, 0.0)])
        channel += 1

    channel += 1
    for card, shot, a, b in CARDS:
        path = os.path.join(shots.BUILD, "cards", cut, card + ".png")
        if not os.path.exists(path):
            continue
        first = shots.start(shot) + a - 1
        last = shots.start(shot) + min(b, shots.SHOTS[shot] + (0 if shot == "end" else shots.FADE)) - 1
        if first > film_end:
            continue
        strip = ed.strips.new_image(name="card " + card, filepath=path, channel=channel, frame_start=first,
                                    fit_method="ORIGINAL")
        strip.frame_final_end = last + 1
        strip.blend_type = "ALPHA_OVER"
        if shot == "end":
            end = shots.start("end") + shots.SHOTS["end"] - 1
            key_alpha(strip, [(first, 0.0), (first + 24, 1.0), (end - 18, 1.0), (end, 0.0)])
        else:
            key_alpha(strip, [(first, 0.0), (first + CARD_FADE, 1.0), (last - CARD_FADE, 1.0), (last, 0.0)])
        channel += 1

    ff = r.ffmpeg
    r.image_settings.media_type = "VIDEO"      # Blender 5: pick the media type before the format
    r.image_settings.file_format = "FFMPEG"
    ff.format = "MPEG4"
    ff.codec = "H264"
    ff.constant_rate_factor = "PERC_LOSSLESS"
    ff.ffmpeg_preset = "BEST"
    ff.gopsize = shots.FPS
    ff.audio_codec = "NONE"
    if sound:
        ed.strips.new_sound(name="sound", filepath=sound, channel=channel, frame_start=1)
        ff.audio_codec = "AAC"
        ff.audio_bitrate = 320
        ff.audio_channels = "STEREO"
        ff.audio_mixrate = 48000
    if draft or PARTIAL:
        filename = filename.replace(".mp4", "-partial.mp4" if PARTIAL else "-draft.mp4")
    r.filepath = os.path.join(shots.BUILD if draft or PARTIAL else shots.HERE, filename)
    return scene


def breakdown(ed, cut, start, channel):
    """The four passes, one after another, each wiping in over the last (left to right)."""
    previous = None
    for k, (layer, _) in enumerate(shots.BREAKDOWN):
        folder = shots.frames_dir("breakdown", layer)
        first, last = shots.layer_frames(layer)
        files = [f"{f:04d}.png" for f in range(first, last + 1)]
        strip = image_strip(ed, "breakdown " + layer, folder, files, channel, start + first - 1)
        grade(strip, GRADE["breakdown"] if layer != "wire" else 0)
        place(strip, cut, "breakdown")
        if k == 0:
            fade_in(strip, start)
        channel += 1
        if previous is not None:
            wipe = ed.strips.new_effect(name=f"wipe {layer}", type="WIPE", channel=channel,
                                        frame_start=start + first - 1, length=shots.WIPE, input1=previous,
                                        input2=strip)
            wipe.transition_type = "SINGLE"
            wipe.direction = "IN"
            wipe.angle = 0.0
            wipe.blur_width = 0.06
            channel += 1
        previous = strip
    return channel


def main():
    only = stage.flag("--cut")
    clip = stage.flag("--clip")
    still = stage.flag("--still", None, int)
    draft = "--draft" in stage.argv()
    global PARTIAL
    PARTIAL = "--partial" in stage.argv()
    sound = stage.flag("--sound", os.path.join(shots.BUILD, "audio", "mix.wav"))
    if "--silent" in stage.argv() or not os.path.exists(sound):
        sound = None
    for cut in ([only] if only else list(CUTS)):
        scene = cut_scene(cut, clip, draft, sound)
        if still:
            scene.render.image_settings.media_type = "IMAGE"
            scene.render.image_settings.file_format = "PNG"
            scene.render.image_settings.color_mode = "RGB"
            scene.render.image_settings.color_depth = "8"
            scene.frame_set(still)
            folder = os.path.join(shots.BUILD, "tests")
            os.makedirs(folder, exist_ok=True)
            scene.render.filepath = os.path.join(folder, f"edit_{cut}_{still:04d}.png")
            bpy.ops.render.render(write_still=True, scene=scene.name)
            print("Wrote", scene.render.filepath)
            continue
        bpy.ops.render.render(animation=True, scene=scene.name)
        print("Wrote", scene.render.filepath)


main()
