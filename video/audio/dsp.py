"""Small synthesis and effects pieces for the score and the sound effects: numpy and scipy only.

Everything is float32 stereo at RATE, shaped (samples, 2). Times are in seconds.
"""
import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

RATE = 48000
rng = np.random.default_rng(7)


def silence(seconds):
    return np.zeros((int(round(seconds * RATE)), 2), dtype=np.float32)


def hz(note):
    """'A4' → 440, 'F#3', 'Bb2' …"""
    names = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}
    k = names[note[0]]
    rest = note[1:]
    while rest and rest[0] in "#b":
        k += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    return 440.0 * 2 ** ((k + 12 * (int(rest) - 4)) / 12)


def t(seconds):
    return np.arange(int(round(seconds * RATE))) / RATE


def pan(mono, position):
    """Equal-power pan, position −1 (left) … +1 (right)."""
    a = (position + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1).astype(np.float32)


def adsr(n, attack, decay, sustain, release, hold=None):
    """An envelope n samples long: attack, decay to sustain, hold, release (seconds)."""
    a, d, r = (max(1, int(x * RATE)) for x in (attack, decay, release))
    h = max(0, n - a - d - r) if hold is None else int(hold * RATE)
    env = np.concatenate([np.linspace(0, 1, a, endpoint=False) ** 2,
                          1 - (1 - sustain) * np.linspace(0, 1, d, endpoint=False),
                          np.full(h, sustain), sustain * np.linspace(1, 0, r) ** 2])
    if len(env) < n:
        env = np.concatenate([env, np.zeros(n - len(env))])
    return env[:n]


def lowpass(x, cutoff, order=2):
    sos = butter(order, min(cutoff, RATE * 0.45), "low", fs=RATE, output="sos")
    return sosfilt(sos, x, axis=0).astype(np.float32)


def highpass(x, cutoff, order=2):
    sos = butter(order, cutoff, "high", fs=RATE, output="sos")
    return sosfilt(sos, x, axis=0).astype(np.float32)


def bandpass(x, low, high, order=2):
    sos = butter(order, [low, min(high, RATE * 0.45)], "band", fs=RATE, output="sos")
    return sosfilt(sos, x, axis=0).astype(np.float32)


def sweep_filter(x, start_hz, end_hz, width=0.6, steps=48):
    """A band-pass whose centre glides from start_hz to end_hz (log), in overlapping blocks."""
    out = np.zeros_like(x)
    n = len(x)
    block = n // steps + 1
    window = np.hanning(2 * block)
    for k in range(steps):
        a = max(0, k * block - block // 2)
        b = min(n, a + 2 * block)
        centre = start_hz * (end_hz / start_hz) ** (k / max(1, steps - 1))
        seg = bandpass(x[a:b], centre * (1 - width / 2), centre * (1 + width))
        w = window[:b - a]
        out[a:b] += seg * (w[:, None] if x.ndim == 2 else w)
    return out


def saw_pad(freq, seconds, detune_cents=7.0, voices=3, bright=2600.0, spread=0.7):
    """A warm detuned saw pad: additive, each harmonic rolled off above `bright`, voices spread in stereo."""
    tt = t(seconds)
    out = np.zeros((len(tt), 2), dtype=np.float32)
    for v in range(voices):
        cents = detune_cents * (v - (voices - 1) / 2) / max(1, (voices - 1) / 2)
        f = freq * 2 ** (cents / 1200)
        mono = np.zeros(len(tt))
        n_max = int(min(9000, RATE * 0.4) / f)
        drift = 1 + 0.0008 * np.sin(2 * np.pi * (0.13 + 0.05 * v) * tt + v)
        phase = 2 * np.pi * f * np.cumsum(drift) / RATE
        for n in range(1, n_max + 1):
            amp = (1 / n) * np.exp(-n * f / bright)
            if amp < 1e-4:
                break
            mono += amp * np.sin(n * phase + rng.uniform(0, 2 * np.pi))
        out += pan(mono, spread * (v - (voices - 1) / 2) / max(1, (voices - 1) / 2))
    return out / voices


def felt_piano(freq, seconds=4.0, velocity=0.8):
    """A soft, felted piano note: slightly inharmonic partials, highs decaying first, a muted hammer."""
    tt = t(seconds)
    b = 0.00035
    mono = np.zeros(len(tt))
    brightness = 0.35 + 0.65 * velocity
    for n in range(1, 18):
        fn = freq * n * np.sqrt(1 + b * n * n)
        if fn > 12000:
            break
        amp = (velocity / n ** (2.2 - brightness)) * (0.6 if n == 2 else 1.0)
        decay = 0.9 + 0.35 * n * (freq / 260) ** 0.5
        beat = 1 + 0.002 * np.sin(2 * np.pi * 0.7 * tt * n)
        mono += amp * np.exp(-decay * tt) * np.sin(2 * np.pi * fn * tt * beat)
    mono += 0.6 * velocity * np.exp(-3.0 * tt) * np.sin(2 * np.pi * freq * tt)    # the long fundamental
    attack = np.minimum(1, tt / 0.004)
    hammer = lowpass(rng.standard_normal(len(tt)) * np.exp(-tt / 0.012), 900 + 1200 * velocity, 1)
    mono = mono * attack + 0.15 * velocity * hammer
    mono *= np.minimum(1, (seconds - tt) / 0.08)                                   # damper at the end
    return mono.astype(np.float32)


def pluck(freq, seconds=1.2, brightness=0.5, damping=0.996):
    """Karplus–Strong: a plucked string (nylon / harp-like), computed one period at a time."""
    period = RATE / freq
    p = int(period)
    frac = period - p
    n = int(seconds * RATE)
    excite = lowpass(rng.uniform(-1, 1, p + 2), 1500 + 9000 * brightness, 1)
    out = np.zeros(n + p + 2)
    out[:p + 2] = excite
    k = p + 2
    while k < n + p + 2:
        m = min(p, n + p + 2 - k)
        prev = out[k - p - 1:k - p - 1 + m + 1]
        a, b2 = prev[1:m + 1], prev[:m]
        out[k:k + m] = damping * ((1 - frac) * (0.5 * a + 0.5 * b2) + frac * b2)
        k += m
    y = out[p + 2:p + 2 + n]
    y *= np.minimum(1, (seconds - t(seconds)[:len(y)]) / 0.05)
    return y.astype(np.float32)


def bell(freq, seconds=3.0, amp=1.0):
    """A small glass bell: inharmonic partials, long ring."""
    tt = t(seconds)
    mono = np.zeros(len(tt))
    for ratio, a, d in ((1.0, 1.0, 1.4), (2.76, 0.45, 2.6), (5.40, 0.22, 4.5), (8.93, 0.1, 7.0)):
        mono += a * np.exp(-d * tt) * np.sin(2 * np.pi * freq * ratio * tt)
    return (amp * mono * np.minimum(1, tt / 0.002)).astype(np.float32)


def kick(seconds=0.45, amp=1.0, tone=52.0):
    """A soft, round kick: a falling sine with a little click."""
    tt = t(seconds)
    f = tone + 70 * np.exp(-tt / 0.035)
    body = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-tt / 0.16)
    click = lowpass(rng.standard_normal(len(tt)) * np.exp(-tt / 0.004), 3000, 1)
    return (amp * (body + 0.08 * click)).astype(np.float32)


def snap(seconds=0.25, amp=1.0):
    """A finger-snap / rim: a short band of noise with a body."""
    tt = t(seconds)
    noise = bandpass(rng.standard_normal(len(tt)), 1200, 5500) * np.exp(-tt / 0.035)
    body = np.sin(2 * np.pi * 330 * tt) * np.exp(-tt / 0.02)
    return (amp * (noise + 0.25 * body)).astype(np.float32)


def shaker(seconds=0.09, amp=1.0):
    tt = t(seconds)
    env = np.minimum(1, tt / 0.012) * np.exp(-tt / 0.03)
    return (amp * highpass(rng.standard_normal(len(tt)), 7000) * env).astype(np.float32)


def noise_swell(seconds, start_hz, end_hz, curve=2.0):
    """A filtered-noise riser or whoosh, gliding from start_hz to end_hz, swelling with `curve`."""
    n = int(seconds * RATE)
    x = np.stack([rng.standard_normal(n), rng.standard_normal(n)], axis=1).astype(np.float32)
    x = sweep_filter(x, start_hz, end_hz)
    env = np.linspace(0, 1, n) ** curve
    return (x * env[:, None]).astype(np.float32)


def reverb_ir(seconds=2.8, predelay=0.02, damping=5500.0, seed=3):
    """A stereo hall impulse response: decorrelated noise, decaying, with highs dying faster."""
    r = np.random.default_rng(seed)
    n = int(seconds * RATE)
    tt = np.arange(n) / RATE
    ir = np.zeros((n + int(predelay * RATE), 2), dtype=np.float32)
    for c in range(2):
        noise = r.standard_normal(n)
        bright = lowpass(noise, damping, 1)
        dark = lowpass(noise, damping / 5, 1)
        mix = np.exp(-tt * 6.9 / (seconds * 0.55)) * bright + np.exp(-tt * 6.9 / seconds) * dark
        ir[int(predelay * RATE):, c] = mix
    ir /= np.sqrt(np.sum(ir ** 2) / 2)
    return ir


def reverb(x, ir, wet=0.3):
    """Convolves a stereo signal with a stereo IR (left→left, right→right), mixed with the dry signal."""
    out = np.zeros((len(x) + len(ir) - 1, 2), dtype=np.float32)
    for c in range(2):
        out[:, c] = fftconvolve(x[:, c], ir[:, c])
    out[:len(x)] = out[:len(x)] * wet + x * (1 - wet)
    out[len(x):] *= wet
    return out[:len(x)]


def place(track, sound, at, gain=1.0):
    """Adds `sound` (mono or stereo) into `track` starting at `at` seconds."""
    if sound.ndim == 1:
        sound = pan(sound, 0.0)
    a = int(round(at * RATE))
    if a >= len(track):
        return
    if a < 0:
        sound, a = sound[-a:], 0
    b = min(len(track), a + len(sound))
    track[a:b] += gain * sound[:b - a]


def envelope(x, attack=0.01, release=0.25):
    """A smooth level follower of a (mono or stereo) signal: fast up, slow down."""
    mono = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    hop = 240
    blocks = np.sqrt(np.add.reduceat(mono ** 2, np.arange(0, len(mono), hop)) / hop)
    out = np.zeros_like(blocks)
    up, down = np.exp(-hop / (attack * RATE)), np.exp(-hop / (release * RATE))
    level = 0.0
    for k, v in enumerate(blocks):
        level = v + (level - v) * (up if v > level else down)
        out[k] = level
    return np.repeat(out, hop)[:len(mono)]


def soft_clip(x, drive=1.0):
    return (np.tanh(drive * x) / np.tanh(drive)).astype(np.float32)
