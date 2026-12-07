"""The film's sound: the voice, the music under it, the effects, mastered for social video.

    python audio/mix.py [--music other.wav] [--no-voice]      → build/audio/mix.wav (48 kHz, 24-bit stereo)

- Voice: a low cut, a little less box and a little more presence, gentle compression, a touch of room
  so it doesn't sound like it's in a vacuum.
- Music: sits up in the gaps and dips about 9 dB under every line (it starts to dip just before a line
  and comes back up after it), so the words are always clear.
- Effects: under the voice a little, too.
- Master: −14 LUFS integrated, peaks under −1 dBTP (what LinkedIn, YouTube and Instagram play at).

--music swaps the score for a track of your own (it's looped or cut to the film's length and ducked
the same way).
"""
import os
import sys

import numpy as np
import pyloudnorm
import soundfile as sf
from scipy.ndimage import minimum_filter1d
from scipy.signal import resample_poly, sosfilt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import story  # noqa: E402
from dsp import RATE, envelope, highpass, reverb, reverb_ir  # noqa: E402

BUILD = os.path.join(os.path.dirname(HERE), "build", "audio")
TARGET_LUFS = -14.0
CEILING_DBTP = -1.0
DUCK_DB = 9.0


def args():
    a = sys.argv[1:]
    return {a[k][2:]: (a[k + 1] if k + 1 < len(a) and not a[k + 1].startswith("--") else True)
            for k in range(len(a)) if a[k].startswith("--")}


def read(path, channels=2):
    x, rate = sf.read(path, dtype="float32", always_2d=True)
    if rate != RATE:
        x = resample_poly(x, RATE, rate, axis=0).astype(np.float32)
    if x.shape[1] == 1 and channels == 2:
        x = np.repeat(x, 2, axis=1)
    n = int(story.LENGTH * RATE)
    if len(x) < n:
        x = np.concatenate([x, np.zeros((n - len(x), x.shape[1]), dtype=np.float32)])
    return x[:n]


def biquad(kind, f0, gain_db=0.0, q=0.707):
    """RBJ cookbook peaking / shelving filter as a second-order section."""
    a = 10 ** (gain_db / 40)
    w = 2 * np.pi * f0 / RATE
    alpha = np.sin(w) / (2 * q)
    cw = np.cos(w)
    if kind == "peak":
        b = [1 + alpha * a, -2 * cw, 1 - alpha * a]
        d = [1 + alpha / a, -2 * cw, 1 - alpha / a]
    elif kind == "high_shelf":
        s = 2 * np.sqrt(a) * alpha
        b = [a * ((a + 1) + (a - 1) * cw + s), -2 * a * ((a - 1) + (a + 1) * cw), a * ((a + 1) + (a - 1) * cw - s)]
        d = [(a + 1) - (a - 1) * cw + s, 2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - s]
    else:
        raise ValueError(kind)
    return np.array([[b[0] / d[0], b[1] / d[0], b[2] / d[0], 1.0, d[1] / d[0], d[2] / d[0]]])


def compress(x, threshold_db=-22.0, ratio=3.0, attack=0.005, release=0.12):
    level = envelope(x, attack, release)
    db = 20 * np.log10(level + 1e-9)
    over = np.maximum(0, db - threshold_db)
    gain = 10 ** (-over * (1 - 1 / ratio) / 20)
    return (x * (gain[:, None] if x.ndim == 2 else gain)).astype(np.float32)


def voice_chain(v):
    v = highpass(v, 85, 2)
    for sos in (biquad("peak", 320, -2.5, 1.0), biquad("peak", 3500, 2.0, 0.9), biquad("high_shelf", 9000, 2.0)):
        v = sosfilt(sos, v, axis=0).astype(np.float32)
    v = compress(v)
    return reverb(v, reverb_ir(0.45, predelay=0.008, damping=6500, seed=21), 0.07)


def loudness(x):
    return pyloudnorm.Meter(RATE).integrated_loudness(x)


def gain_to(x, lufs):
    return x * 10 ** ((lufs - loudness(x)) / 20)


def limit(x, ceiling_db, lookahead=0.004, release=0.08):
    """A look-ahead peak limiter, measured on a 4× oversampled signal so the true peaks stay under."""
    ceiling = 10 ** (ceiling_db / 20)
    up = resample_poly(x, 4, 1, axis=0)
    peak = np.abs(up).max(axis=1).reshape(-1, 4).max(axis=1)[:len(x)]
    want = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    n = int(lookahead * RATE)
    held = minimum_filter1d(want, size=2 * n + 1)        # the lowest gain needed within the look-ahead
    gain = np.empty_like(held)
    g, rel = 1.0, np.exp(-1 / (release * RATE))
    for k, h in enumerate(held):
        g = h if h < g else h + (g - h) * rel
        gain[k] = g
    return (x * gain[:, None]).astype(np.float32)


def main():
    opts = args()
    music_path = opts.get("music") if isinstance(opts.get("music"), str) else os.path.join(BUILD, "music.wav")
    music = read(music_path)
    sfx = read(os.path.join(BUILD, "sfx.wav"))
    voice = np.zeros_like(music) if opts.get("no-voice") else voice_chain(read(os.path.join(BUILD, "voice.wav")))

    voice = gain_to(voice, -16.0) if voice.any() else voice
    # Ducking: follow the voice (looking 150 ms ahead so the music starts to dip before a word).
    ahead = int(0.15 * RATE)
    follow = envelope(np.concatenate([voice[ahead:], np.zeros((ahead, 2), dtype=np.float32)]), 0.06, 0.45)
    speaking = np.clip(20 * np.log10(follow + 1e-9) + 50, 0, 12) / 12            # 0 silent … 1 talking
    duck = 10 ** (-DUCK_DB * speaking / 20)
    music = gain_to(music, -17.0) * duck[:, None]
    sfx = gain_to(sfx, -24.0) * (10 ** (-4 * speaking / 20))[:, None]

    stems = os.path.join(BUILD, "stems")                                         # for your own editor
    os.makedirs(stems, exist_ok=True)
    for name, part in (("voice", voice), ("music", music), ("sfx", sfx)):
        sf.write(os.path.join(stems, name + ".wav"), part, RATE, subtype="FLOAT")
    mix = voice + music + sfx
    mix = gain_to(mix, TARGET_LUFS)
    mix = limit(mix, CEILING_DBTP - 0.3)
    mix = gain_to(mix, TARGET_LUFS) if loudness(mix) < TARGET_LUFS - 0.3 else mix
    mix = limit(mix, CEILING_DBTP - 0.3)
    fade = int(0.75 * RATE)                                                      # the picture fades too
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]

    path = os.path.join(BUILD, "mix.wav")
    sf.write(path, mix, RATE, subtype="PCM_24")
    up = resample_poly(mix, 4, 1, axis=0)
    print(f"Wrote {path}: {loudness(mix):.1f} LUFS, true peak {20 * np.log10(np.abs(up).max()):.1f} dBTP")


if __name__ == "__main__":
    main()
