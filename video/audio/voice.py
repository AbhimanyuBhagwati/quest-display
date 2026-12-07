"""The narration's voice, made on this Mac with Qwen3-TTS (Apache 2.0) through mlx-audio: nothing leaves it.

    python audio/voice.py design [--takes 4]                 candidate voices    → build/audio/design/
    python audio/voice.py lines [--design 2] [--takes 3]     every line, in voice 2 (story.DESIGN) → build/audio/lines/
    python audio/voice.py place [--pick 4=2,9=1]             lines at their times  → build/audio/voice.wav

(`python` is build/audio-env/bin/python; see README.md.) A voice is designed from story.VOICE, a description
in words, then every line is spoken by cloning that one designed voice, so it stays the same person
throughout. Each take is transcribed back with Whisper and scored against the script, so a take that
slurs or skips a word isn't picked.
"""
import json
import os
import re
import sys

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import story  # noqa: E402

BUILD = os.path.join(os.path.dirname(HERE), "build", "audio")
DESIGN_MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16"
CLONE_MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16"
WHISPER = "mlx-community/whisper-large-v3-turbo"
RATE = 48000                     # the film's sound
DESIGN_TEXT = " ".join(line for _, line in story.LINES[:3])


def args():
    a = sys.argv[1:]
    opts = {}
    for k, v in enumerate(a):
        if v.startswith("--") and k + 1 < len(a):
            opts[v[2:]] = a[k + 1]
    return a[0] if a else "", opts


def speak(results):
    """Joins a generator's chunks into one mono float array."""
    chunks = [np.array(r.audio, dtype=np.float32) for r in results]
    return np.concatenate(chunks), results[0].sample_rate if results else 24000


def trim(audio, rate, floor_db=-45.0, pad=0.06):
    """Cuts the silence before and after the words (keeping `pad` seconds of air)."""
    hop = int(rate * 0.01)
    frames = len(audio) // hop
    level = np.array([np.sqrt(np.mean(audio[i * hop:(i + 1) * hop] ** 2) + 1e-12) for i in range(frames)])
    loud = np.where(20 * np.log10(level) > floor_db + 20 * np.log10(level.max()))[0]
    if not len(loud):
        return audio
    a = max(0, loud[0] * hop - int(pad * rate))
    b = min(len(audio), (loud[-1] + 1) * hop + int(pad * rate))
    out = audio[a:b].copy()
    fade = int(0.01 * rate)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out


def words(text):
    """Words to compare, with the ways Whisper writes numbers and names folded together."""
    text = text.lower()
    for said, written in (("a hundred and twenty", "120"), ("metaquest", "meta quest"), ("usb-c", "usb c"),
                          ("path-traced", "path traced"), ("360-degree", "360 degree")):
        text = text.replace(said, written)
    return re.findall(r"[a-z0-9']+", text)


def wer(said, meant):
    """Word error rate of `said` against `meant` (edit distance over words)."""
    a, b = words(said), words(meant)
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return d[len(b)] / max(1, len(b))


class Ear:
    """Whisper, to hear back what a take actually says."""

    def __init__(self):
        from mlx_audio.stt.utils import load_model
        self.model = load_model(WHISPER)
        if getattr(self.model, "_processor", None) is None:     # the MLX repo ships no tokenizer files
            from transformers import WhisperProcessor
            self.model._processor = WhisperProcessor.from_pretrained("openai/whisper-large-v3-turbo")

    def __call__(self, path):
        result = self.model.generate(path, language="en")
        return result.text.strip()


def design(opts):
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model
    model = load_model(DESIGN_MODEL)
    folder = os.path.join(BUILD, "design")
    os.makedirs(folder, exist_ok=True)
    ear = Ear()
    report = []
    for take in range(1, int(opts.get("takes", 4)) + 1):
        mx.random.seed(take)
        audio, rate = speak(list(model.generate_voice_design(text=DESIGN_TEXT, instruct=story.VOICE,
                                                             language="english")))
        audio = trim(audio, rate)
        path = os.path.join(folder, f"voice{take}.wav")
        sf.write(path, audio, rate)
        with open(os.path.join(folder, "text.txt"), "w") as f:     # what the voices say (cloning needs it)
            f.write(DESIGN_TEXT)
        heard = ear(path)
        report.append({"take": take, "seconds": round(len(audio) / rate, 2), "wer": round(wer(heard, DESIGN_TEXT), 3),
                       "heard": heard})
        print(f"voice {take}: {len(audio) / rate:.1f} s, wer {report[-1]['wer']:.2f}: {heard}")
    with open(os.path.join(folder, "report.json"), "w") as f:
        json.dump(report, f, indent=1)


def lines(opts):
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model
    voice = os.path.join(BUILD, "design", f"voice{opts.get('design', story.DESIGN)}.wav")
    said = open(os.path.join(BUILD, "design", "text.txt")).read()
    model = load_model(CLONE_MODEL)
    folder = os.path.join(BUILD, "lines")
    os.makedirs(folder, exist_ok=True)
    ear = Ear()
    only = {int(v) for v in opts["only"].split(",")} if "only" in opts else None
    path_report = os.path.join(folder, "report.json")
    report = json.load(open(path_report)) if os.path.exists(path_report) else {}
    for k, (_, line) in enumerate(story.LINES, 1):
        if only and k not in only:
            continue
        report[str(k)] = []
        for take in range(1, int(opts.get("takes", 3)) + 1):
            mx.random.seed(100 * k + take)
            audio, rate = speak(list(model.generate(text=line, ref_audio=voice, ref_text=said,
                                                    lang_code="english")))
            audio = trim(audio, rate)
            path = os.path.join(folder, f"line{k:02d}_take{take}.wav")
            sf.write(path, audio, rate)
            heard = ear(path)
            report[str(k)].append({"take": take, "seconds": round(len(audio) / rate, 2),
                                   "wer": round(wer(heard, line), 3), "heard": heard})
            print(f"line {k} take {take}: {len(audio) / rate:.1f} s, wer {report[str(k)][-1]['wer']:.2f}: {heard}")
    with open(path_report, "w") as f:
        json.dump(report, f, indent=1)


def best(report, k, room):
    """Among the takes with the fewest word errors, the one of typical length (not rushed, not dragged)
    that ends before the next line; if none does, the shortest."""
    takes = report[str(k)]
    fewest = min(t["wer"] for t in takes)
    good = sorted((t for t in takes if t["wer"] == fewest), key=lambda t: t["seconds"])
    fits = [t for t in good if t["seconds"] <= room]
    return (fits[(len(fits) - 1) // 2] if fits else good[0])["take"]


def place(opts):
    folder = os.path.join(BUILD, "lines")
    report = json.load(open(os.path.join(folder, "report.json")))
    picks = dict(p.split("=") for p in opts["pick"].split(",")) if "pick" in opts else {}
    track = np.zeros(int(story.LENGTH * RATE), dtype=np.float32)
    timing = []
    for k, (start, line) in enumerate(story.LINES, 1):
        room = (story.LINES[k][0] if k < len(story.LINES) else story.LENGTH - 1.0) - start - 0.25
        take = int(picks.get(str(k), best(report, k, room)))
        audio, rate = sf.read(os.path.join(folder, f"line{k:02d}_take{take}.wav"), dtype="float32")
        audio = resample_poly(audio, RATE, rate).astype(np.float32)
        a = int(start * RATE)
        b = min(len(track), a + len(audio))
        track[a:b] += audio[:b - a]
        timing.append((k, take, start, start + len(audio) / RATE))
    for k, (_, take, a, b) in enumerate(timing):
        nxt = timing[k + 1][2] if k + 1 < len(timing) else story.LENGTH
        flag = "  OVERLAPS the next line" if b > nxt else ""
        print(f"line {timing[k][0]:2d} take {take}: {a:5.1f}–{b:5.1f} s{flag}")
    sf.write(os.path.join(BUILD, "voice.wav"), track, RATE, subtype="FLOAT")
    print("Wrote", os.path.join(BUILD, "voice.wav"))


if __name__ == "__main__":
    command, opts = args()
    {"design": design, "lines": lines, "place": place}[command](opts)
