"""The sound effects, made here from noise and tones and timed to what happens in the shots.

    python audio/sfx.py        → build/audio/sfx.wav

The first star's chime and the sky's glints, the screens powering on, the Library's fire, a whoosh for each
of the breakdown's wipes, and the atlas folding, spinning and clicking its faces into place. Frame numbers
come from the scripts that animate them (room.py's opening, edit.py's wipes, atlas.py's CURL … OPEN).
"""
import os
import sys

import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import shots  # noqa: E402
import story  # noqa: E402
from dsp import (RATE, bandpass, bell, highpass, hz, lowpass, noise_swell, pan, place, reverb,  # noqa: E402
                 reverb_ir, rng, silence, sweep_filter)

BUILD = os.path.join(os.path.dirname(HERE), "build", "audio")


def when(shot, frame):
    """Seconds into the film of a shot's frame (frames from 1)."""
    return (shots.start(shot) + frame - 2) / shots.FPS


def moving_pan(mono, start, end):
    """Pans `mono` from `start` to `end` (−1 left … +1 right) over its length."""
    p = np.linspace(start, end, len(mono))
    a = (p + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1).astype(np.float32)


def whoosh(seconds, low, high, start_pan=0.0, end_pan=0.0, peak=0.55):
    """Air moving past: noise through a gliding band, swelling to `peak` of the way through, then away."""
    n = int(seconds * RATE)
    x = sweep_filter(rng.standard_normal(n).astype(np.float32), low, high, width=0.9)
    tt = np.linspace(0, 1, n)
    env = np.where(tt < peak, (tt / peak) ** 2, ((1 - tt) / (1 - peak)) ** 1.5)
    return moving_pan(x * env, start_pan, end_pan)


def tick(freq, amp=1.0):
    """A small wooden click with a pitch: where an atlas face lands."""
    tt = np.arange(int(0.25 * RATE)) / RATE
    body = np.sin(2 * np.pi * freq * tt) * np.exp(-tt / 0.03) + 0.4 * np.sin(2 * np.pi * freq * 2.7 * tt) * np.exp(-tt / 0.012)
    click = bandpass(rng.standard_normal(len(tt)), 2000, 9000) * np.exp(-tt / 0.002)
    return (amp * (0.8 * body + 0.3 * click)).astype(np.float32)


def fire(seconds, rate=11.0):
    """A wood fire: a low roar that breathes, with crackles and the odd pop."""
    n = int(seconds * RATE)
    tt = np.arange(n) / RATE
    breathe = 0.65 + 0.35 * lowpass(rng.standard_normal(n) * 6, 2.0, 1)
    roar = lowpass(rng.standard_normal(n), 500, 2) * breathe * 0.5
    out = np.stack([roar, lowpass(rng.standard_normal(n), 500, 2) * breathe * 0.5], axis=1).astype(np.float32)
    k = 0.0
    while True:
        k += rng.exponential(1 / rate)
        if k >= seconds - 0.05:
            break
        length = rng.uniform(0.002, 0.008)
        m = int(length * RATE)
        burst = rng.standard_normal(m) * np.exp(-np.arange(m) / (m / 3))
        burst = bandpass(burst, rng.uniform(1200, 2500), rng.uniform(5000, 11000))
        amp = rng.lognormal(-1.6, 0.8)
        if rng.random() < 0.06:      # a pop: a louder crack with a little body
            amp *= 3
            body = np.sin(2 * np.pi * rng.uniform(180, 320) * np.arange(int(0.04 * RATE)) / RATE) * np.exp(-np.arange(int(0.04 * RATE)) / (0.008 * RATE))
            place(out, pan(body.astype(np.float32) * amp * 0.3, rng.uniform(-0.3, 0.3)), k)
        place(out, pan(burst.astype(np.float32) * amp, rng.uniform(-0.4, 0.4)), k)
    fade = int(0.8 * RATE)
    out[:fade] *= np.linspace(0, 1, fade)[:, None]
    out[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return out


def opening(track):
    star = when("opening", 22)
    place(track, pan(bell(hz("E6"), 4.0, 0.25), 0.1), star + 0.25)                # the first star
    place(track, pan(bell(hz("B6"), 3.5, 0.08), 0.15), star + 0.45)
    # the sky spreading: glints, more and wider as it reaches out (frames 52–170)
    a, b = when("opening", 52), when("opening", 170)
    notes = ["D6", "E6", "F#6", "A6", "B6", "D7", "E7"]
    for k in range(34):
        u = (k / 34) ** 0.7
        at = a + (b - a) * u + rng.uniform(-0.1, 0.1)
        place(track, pan(bell(hz(notes[rng.integers(len(notes))]), 2.5, 0.035 * (0.4 + u)), rng.uniform(-0.3 - 0.6 * u, 0.3 + 0.6 * u)), at)
    # the screens powering on (frames 150–196): a warm hum that opens up, and a soft tone
    on = when("opening", 150)
    seconds = (196 - 150) / shots.FPS + 1.5
    n = int(seconds * RATE)
    tt = np.arange(n) / RATE
    hum = sum(np.sin(2 * np.pi * hz(note) * tt) / (1 + j) for j, note in enumerate(("D3", "A3", "D4", "A4")))
    hum = lowpass((hum * np.minimum(1, tt / 1.2) * np.minimum(1, (seconds - tt) / 0.9)).astype(np.float32), 1800)
    place(track, pan(hum * 0.06, 0.0), on)
    place(track, whoosh(1.6, 300, 3000, -0.2, 0.2, 0.7) * 0.05, on - 0.3)


def library(track):
    a, b = when("library", 1), when("library", shots.SHOTS["library"])
    sound = fire(b - a)
    n = len(sound)
    drift = np.linspace(1.0, 0.55, n)[:, None]          # the camera turns away from the hearth
    place(track, sound * drift * np.array([1.0, 0.55], dtype=np.float32), a, 0.35)


def breakdown(track):
    for layer, first in shots.BREAKDOWN[1:]:            # one whoosh per wipe, left to right like the wipe
        at = when("breakdown", first)
        place(track, whoosh(1.0, 500, 6000, -0.8, 0.8, 0.45), at - 0.15, 0.10)


def atlas(track):
    curl = when("atlas", 26)
    place(track, whoosh(1.4, 250, 2200, 0.0, 0.0, 0.6), curl, 0.08)               # pages curling into globes
    place(track, pan(tick(hz("A4"), 0.18), 0.0), when("atlas", 80))               # globe → cube faces
    place(track, whoosh(2.6, 200, 1500, -0.6, 0.6, 0.5), when("atlas", 80), 0.07)  # the spin
    tt = np.arange(int(1.4 * RATE)) / RATE                                        # squaring up: a rising glide
    glide = np.sin(2 * np.pi * np.cumsum(hz("D5") * 2 ** (tt / 1.4)) / RATE) * np.minimum(1, tt / 0.3) * np.minimum(1, (1.4 - tt) / 0.4)
    place(track, pan(glide.astype(np.float32), 0.0), when("atlas", 104), 0.03)
    landing = ["D5", "E5", "F#5", "A5", "B5", "D6"]
    for i in range(6):                                                            # six faces fly to their slots
        leave = when("atlas", 140 + 5 * i)
        place(track, whoosh(1.25, 400, 3500, rng.uniform(-0.4, 0.4), rng.uniform(-0.6, 0.6), 0.5), leave, 0.035)
        place(track, pan(tick(hz(landing[i]), 0.22), (-0.5 + 0.2 * i)), leave + 30 / shots.FPS)


def main():
    track = silence(story.LENGTH + 4)
    opening(track)
    library(track)
    breakdown(track)
    atlas(track)
    track = reverb(track, reverb_ir(1.8, damping=6000, seed=11), 0.25)
    track = highpass(track[:int(story.LENGTH * RATE)], 40)
    os.makedirs(BUILD, exist_ok=True)
    path = os.path.join(BUILD, "sfx.wav")
    sf.write(path, track, RATE, subtype="FLOAT")
    print("Wrote", path, f"peak {np.abs(track).max():.2f}")


if __name__ == "__main__":
    main()
