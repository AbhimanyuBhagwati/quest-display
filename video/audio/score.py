"""The film's music, composed here in code (so it's original, and every cut lands on a downbeat).

    python audio/score.py        → build/audio/music.wav

96 beats a minute: a bar is 2.5 s, exactly 60 frames, so the cuts (10, 17.5, 25, 32.5 s), the breakdown's
wipes (35, 37.5, 40 s), the atlas opening (42.5 s) and the end card (50 s) all fall on a bar. D major:

    bars 1–4    intro: a pad grows under the first star, a few piano notes, the title
    bars 5–10   Cinema and Library: a soft kick, a plucked arpeggio, a round bass
    bars 11–16  Great hall and the breakdown: shaker and snaps come in; a layer more on every wipe
    bars 17–20  atlas: a new turn of chords, a riser into the end
    bars 21–24  end card: the home chord, the drums stop, the piano says goodbye

The music is left full here; mix.py lowers it under the voice.
"""
import os
import sys

import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import story  # noqa: E402
from dsp import (RATE, bell, felt_piano, hz, kick, lowpass, noise_swell, pan, place, pluck, reverb,  # noqa: E402
                 reverb_ir, saw_pad, shaker, silence, snap, soft_clip, highpass, rng)

BUILD = os.path.join(os.path.dirname(HERE), "build", "audio")
BPM = 96
BEAT = 60 / BPM
BAR = 4 * BEAT

VOICINGS = {
    "D": ["D3", "A3", "D4", "F#4", "A4", "E5"],
    "Dmaj9": ["D3", "A3", "C#4", "F#4", "A4", "E5"],
    "Bm7": ["B2", "F#3", "D4", "F#4", "A4", "D5"],
    "Gmaj7": ["G2", "D3", "B3", "F#4", "B4", "D5"],
    "Asus4": ["A2", "E3", "D4", "E4", "A4", "D5"],
    "A": ["A2", "E3", "C#4", "E4", "A4", "C#5"],
    "Em7": ["E3", "B3", "D4", "G4", "B4", "E5"],
    "D/F#": ["F#2", "A3", "D4", "F#4", "A4", "D5"],
    "G/D": ["D3", "B3", "D4", "F#4", "G4", "B4"],
}
ROOTS = {"D": "D2", "Dmaj9": "D2", "Bm7": "B1", "Gmaj7": "G1", "Asus4": "A1", "A": "A1", "Em7": "E2",
         "D/F#": "F#1", "G/D": "D2"}
# One chord a bar (a bar given as a pair changes half way).
CHORDS = ["D", "D", "Gmaj7", ("Asus4", "A"),
          "D", "Bm7", "Gmaj7", "A", "D", "Bm7",
          "Gmaj7", "A", "D", "Bm7", "Gmaj7", ("Asus4", "A"),
          "Em7", "D/F#", "Gmaj7", ("Asus4", "A"),
          "Dmaj9", "Dmaj9", "G/D", "Dmaj9"]
# The piano: (bar, beat, note, velocity). Sparse, and mostly where nobody's talking.
MELODY = [
    (2, 0, "A4", 0.35), (2, 2, "F#5", 0.3),
    (3, 0, "E5", 0.35), (3, 1.5, "D5", 0.3), (3, 2, "B4", 0.3),
    (4, 0, "A4", 0.38), (4, 0.12, "C#5", 0.35), (4, 0.24, "E5", 0.35), (4, 2.5, "A5", 0.3),
    (7, 2, "D5", 0.35), (7, 3, "F#5", 0.38), (8, 0, "E5", 0.4), (8, 2, "C#5", 0.35),
    (10, 2, "F#5", 0.4), (10, 3, "A5", 0.38),
    # the great hall: having fun
    (12, 2, "F#5", 0.55), (12, 2.5, "A5", 0.5), (12, 3, "B5", 0.55),
    (13, 0, "A5", 0.6), (13, 1.5, "F#5", 0.5), (13, 2, "E5", 0.5), (13, 3, "D5", 0.5),
    (14, 0, "F#5", 0.55), (14, 0.5, "D5", 0.4),
    # the breakdown's light pass, then the atlas
    (16, 2, "E5", 0.45), (16, 3, "C#5", 0.45), (17, 0, "B4", 0.5), (17, 2, "G5", 0.4),
    (20, 2, "E5", 0.45), (20, 3, "A5", 0.5),
    # the end: home, and a goodbye
    (21, 0, "D4", 0.55), (21, 0.1, "A4", 0.5), (21, 0.2, "F#5", 0.55), (21, 0.3, "A5", 0.6),
    (23, 3, "E5", 0.4), (24, 0, "D5", 0.45), (24, 0.5, "F#5", 0.4), (24, 1, "A5", 0.42), (24, 2, "D6", 0.35),
]


def at(bar, beat=0.0):
    return (bar - 1) * BAR + beat * BEAT


def chord_at(bar, beat=0.0):
    c = CHORDS[bar - 1]
    if isinstance(c, tuple):
        return c[0] if beat < 2 else c[1]
    return c


def jitter(seconds=0.008):
    return rng.uniform(-seconds, seconds)


def pads(length):
    """Held chords, with long crossfades between them; a chord held over several bars is one note."""
    track = silence(length)
    spans = []
    for bar in range(1, len(CHORDS) + 1):
        for half in ((0, 2) if isinstance(CHORDS[bar - 1], tuple) else (0,)):
            name = chord_at(bar, half)
            start = at(bar, half)
            if spans and spans[-1][0] == name:
                continue
            spans.append([name, start])
    for k, (name, start) in enumerate(spans):
        end = spans[k + 1][1] if k + 1 < len(spans) else length
        seconds = end - start + 1.6
        level = 0.55 if start < at(5) else 0.7                    # the intro is quieter
        if start >= at(21):
            level = 0.85
        bright = 2400 if start < at(11) else (3400 if start < at(21) else 3000)
        note = silence(seconds)
        for v, n in enumerate(VOICINGS[name]):
            note += saw_pad(hz(n), seconds, bright=bright) * (0.8 if v == 0 else 1.0)
        env = np.ones(len(note))
        fade_in = int((1.6 if start < at(2) else 0.6) * RATE)
        env[:fade_in] = np.linspace(0, 1, fade_in) ** 1.5
        tail = int(1.6 * RATE)
        env[-tail:] *= np.linspace(1, 0, tail) ** 1.5
        place(track, note * env[:, None] * level / 6, start - (0.3 if k else -2.0))
    return highpass(track, 140)


def shimmer(length):
    """A high, quiet halo over the pads: the chord's top notes two octaves up, breathing slowly."""
    track = silence(length)
    for bar in range(2, 25):
        for half in (0, 2):
            name = chord_at(bar, half)
            seconds = 2 * BEAT + 1.2
            tt = np.arange(int(seconds * RATE)) / RATE
            env = np.minimum(1, tt / 0.6) * np.minimum(1, (seconds - tt) / 0.8)
            for k, n in enumerate(VOICINGS[name][-3:]):
                f = hz(n) * 4
                wobble = 0.6 + 0.4 * np.sin(2 * np.pi * (0.3 + 0.11 * k) * tt + k)
                tone = np.sin(2 * np.pi * f * tt + rng.uniform(0, 6.3)) * wobble * env
                level = 0.012 if bar < 5 else (0.016 if bar < 21 else 0.02)
                place(track, pan(tone.astype(np.float32), (-0.6, 0.6, 0.0)[k]), at(bar, half) - 0.4, level)
    return track


def piano(length):
    track = silence(length + 6)
    for bar, beat, note, velocity in MELODY:
        sound = felt_piano(hz(note), 4.5 if bar < 21 else 6.0, velocity)
        place(track, pan(sound, rng.uniform(-0.25, 0.25)), at(bar, beat) + jitter(), 0.55)
    return track[:int(length * RATE)]


def arpeggio(length):
    """Plucked eighths over the chord, from the Cinema to the end card, with a dotted-eighth echo."""
    track = silence(length)
    for bar in range(5, 21):
        for step in range(8):
            beat = step / 2
            name = chord_at(bar, beat)
            tones = [n for n in VOICINGS[name] if hz(n) >= hz("D4")]
            order = [0, 2, 1, 3, 2, 1, 3, 2]
            note = tones[order[step] % len(tones)]
            if bar >= 13 and step in (3, 7):
                note = note[:-1] + str(int(note[-1]) + 1)            # an octave up, once the room lifts
            accent = 1.0 if step in (0, 3, 6) else 0.7
            bright = 0.45 if bar < 11 else (0.6 if bar < 15 else 0.75)
            level = (0.22 if bar < 11 else 0.3) * accent
            sound = pluck(hz(note), 1.3, brightness=bright)
            place(track, pan(sound, -0.35 if step % 2 else 0.35), at(bar, beat) + jitter(0.006), level)
    echo = silence(length)
    delay = int(0.75 * BEAT * RATE)
    for k, gain in enumerate((0.38, 0.2, 0.1), 1):
        shifted = np.zeros_like(track)
        shifted[delay * k:] = track[:-delay * k]
        echo += gain * (shifted[:, ::-1] if k % 2 else shifted)    # ping-pong
    return lowpass(track + lowpass(echo, 5000), 10000)


def bass(length):
    track = np.zeros(int(length * RATE), dtype=np.float32)
    for bar in range(5, 25):
        if bar <= 10 or bar >= 21:
            hits = [(0, BAR * (1 if bar < 21 else 1.0))]
        elif bar >= 17:
            hits = [(0, 1.4 * BEAT), (1.5, 0.9 * BEAT), (2, 1.4 * BEAT), (3.5, 0.9 * BEAT)]
        else:
            hits = [(0, 1.4 * BEAT), (1.5, 0.45 * BEAT), (2, 1.4 * BEAT), (3, 0.45 * BEAT), (3.5, 0.45 * BEAT)]
        for beat, seconds in hits:
            name = chord_at(bar, beat)
            f = hz(ROOTS[name])
            n = int((seconds + 0.25) * RATE)
            tt = np.arange(n) / RATE
            tone = np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(4 * np.pi * f * tt) + 0.08 * np.sin(6 * np.pi * f * tt)
            env = np.minimum(1, tt / 0.012) * np.minimum(1, np.maximum(0, (seconds + 0.25 - tt) / 0.25))
            if bar >= 21:
                env *= np.exp(-tt / 2.5)
            a = int(at(bar, beat) * RATE)
            b = min(len(track), a + n)
            track[a:b] += (0.15 * soft_clip(tone * env, 1.4))[:b - a]
    return pan(track, 0.0)


def drums(length):
    track = silence(length)
    for bar in range(5, 21):
        beats = (0, 2) if bar <= 10 or bar >= 17 else (0, 1, 2, 3)
        for beat in beats:
            place(track, kick(amp=0.4 if beat in (0, 2) else 0.28), at(bar, beat))
        if 11 <= bar <= 16:
            for beat in (1, 3):
                place(track, pan(snap(amp=0.16), 0.1), at(bar, beat) + jitter(0.004))
            for s in range(16):
                accent = (1.0, 0.45, 0.7, 0.45)[s % 4]
                place(track, pan(shaker(amp=0.09 * accent), 0.45), at(bar, s / 4) + jitter(0.005))
        if bar <= 10:
            for s in range(16):
                place(track, pan(shaker(amp=0.035 * (1.0, 0.5, 0.75, 0.5)[s % 4]), 0.45), at(bar, s / 4) + jitter(0.005))
        if bar >= 17:
            for s in (1, 3, 5, 7):
                place(track, pan(shaker(amp=0.07), -0.4), at(bar, s / 2) + jitter(0.005))
    return track


def moments(length):
    """Swells into the big changes, and the end card's arrival."""
    track = silence(length)
    place(track, noise_swell(2.4, 300, 5000, 2.5), at(5) - 2.4, 0.05)           # into the Cinema
    place(track, noise_swell(2.5, 400, 7000, 2.5), at(13) - 2.5, 0.05)          # into the breakdown's lift
    place(track, noise_swell(2.5, 250, 9000, 3.0), at(21) - 2.5, 0.08)          # into the end card
    tt = np.arange(int(3.5 * RATE)) / RATE                                      # the end card's low bloom
    boom = np.sin(2 * np.pi * (38 + 30 * np.exp(-tt / 0.15)) * tt) * np.exp(-tt / 1.1)
    place(track, pan(boom.astype(np.float32), 0.0), at(21), 0.45)
    for k, note in enumerate(("D6", "A6", "E6")):                               # light on the breakdown's lit pass
        place(track, pan(bell(hz(note), 3.0, 0.05), (-0.5, 0.5, 0.0)[k]), at(17) - 2.5 + 0.15 * k)
    return track


def main():
    length = story.LENGTH
    hall = reverb_ir(3.2)
    room = reverb_ir(0.9, damping=7000, seed=5)
    music = (reverb(pads(length), hall, 0.35)
             + reverb(piano(length), hall, 0.32)
             + reverb(arpeggio(length), hall, 0.28)
             + bass(length)
             + reverb(drums(length), room, 0.18)
             + reverb(moments(length), hall, 0.4)
             + reverb(shimmer(length), hall, 0.5))
    music = highpass(music, 30, 4)
    music = music + 0.6 * highpass(music, 4500, 2)                  # an air shelf
    fade = int(1.2 * RATE)
    music[-fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    music = soft_clip(music * 0.9, 1.2)
    os.makedirs(BUILD, exist_ok=True)
    path = os.path.join(BUILD, "music.wav")
    sf.write(path, music, RATE, subtype="FLOAT")
    print("Wrote", path, f"peak {np.abs(music).max():.2f}")


if __name__ == "__main__":
    main()
