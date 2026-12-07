"""The showcase's timeline: one place for the frame rate, frame size and every shot's length.

Every shot is rendered once into a 1920 × 1350 frame. The 16:9 cut takes a 1920 × 1080 window of it and the 4:5
cut a 1080 × 1350 window, both at full resolution, so each shot is framed to work in both (the important part
in the middle). Shots overlap by FADE frames in the edit, where they cross-dissolve.

No bpy here: edit.py and the render scripts both read it.
"""
import os

FPS = 24
WIDTH, HEIGHT = 1920, 1350
WIDE = (1920, 1080)       # the 16:9 cut
FEED = (1080, 1350)       # the 4:5 cut (LinkedIn feed)
FADE = 12                 # frames of cross-dissolve between shots

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ENVIRONMENTS = os.path.join(REPO, "quest", "environments")
BUILD = os.path.join(HERE, "build")
# Frames go here; set VIDEO_FRAMES to keep a draft (an animatic, say) apart from the real frames.
FRAMES = os.environ.get("VIDEO_FRAMES", os.path.join(BUILD, "frames"))

# name: frames rendered (including the FADE they share with the next shot)
SHOTS = {
    "opening": 240,       # black, one star, the sky spreads from it, tilt down into Starry; the title
    "cinema": 192,        # down the side aisle towards the big screen
    "library": 192,       # past the fire to the reading table
    "great_hall": 192,    # rising through the floating candles
    "breakdown": 240,     # wireframe, clay, textured, lit
    "atlas": 216,         # the stereo 360° pair folds into the headset's cube atlases
    "end": 240,           # the measured numbers
}
ORDER = list(SHOTS)

# The breakdown's passes: (layer, first frame within the shot). Each wipes in over the one before it in WIPE
# frames, so a layer is on screen from its first frame until the next has wiped over it.
BREAKDOWN = [("wire", 1), ("clay", 61), ("albedo", 121), ("lit", 181)]
WIPE = 16


def start(name):
    """First frame of `name` in the edit (frames from 1)."""
    frame = 1
    for shot in ORDER:
        if shot == name:
            return frame
        frame += SHOTS[shot] - FADE
    raise KeyError(name)


def total():
    return sum(SHOTS.values()) - FADE * (len(SHOTS) - 1)


def layer_frames(layer):
    """(first, last) frames of the breakdown that show `layer`."""
    names = [name for name, _ in BREAKDOWN]
    k = names.index(layer)
    last = BREAKDOWN[k + 1][1] + WIPE - 1 if k + 1 < len(BREAKDOWN) else SHOTS["breakdown"]
    return BREAKDOWN[k][1], last


def pass_frames(kind):
    """(first, last) frames a breakdown render pass needs: the lit pass also writes the albedo layer."""
    if kind == "lit":
        return layer_frames("albedo")[0], layer_frames("lit")[1]
    return layer_frames(kind)


def frames_dir(name, layer=""):
    return os.path.join(FRAMES, name + (("_" + layer) if layer else ""))


if __name__ == "__main__":
    for shot in ORDER:
        print(f"{shot:12s} {start(shot):5d} … {start(shot) + SHOTS[shot] - 1:5d}  ({SHOTS[shot] / FPS:.1f} s)")
    print(f"total {total()} frames, {total() / FPS:.1f} s")
