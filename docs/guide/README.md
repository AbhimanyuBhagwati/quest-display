# How Quest Display was built: a step-by-step guide

This guide teaches how Quest Display works and how it was built, from nothing to a released
open-source app. It follows the order things were actually built: each chapter adds one layer, explains
the ideas behind it, shows the real code, and gives you a checkpoint to prove it works. It also tells you
what went wrong along the way. Most of the learning happened in the mistakes, so they're kept in.

**You don't need to know video, Android or VR beforehand.** You'll get more out of it if you've written
some code before, in any language, and are comfortable in a terminal.

## The whole system in one picture

```
            MAC                                                QUEST 3
 ┌──────────────────────────────────┐                ┌────────────────────────────────────┐
 │ ScreenCaptureKit  (grab pixels)  │                │  MediaCodec  (hardware decoder)    │
 │        │                         │   USB-C cable  │        │                           │
 │        ▼                         │  (adb reverse) │        ▼                           │
 │ VideoToolbox HEVC (compress)     │═══ TCP ═══════►│  Surface → Quest window, or        │
 │        │                         │                │  OpenXR compositor layer (theater) │
 │        ▼                         │◄══ ACK ════════│                                    │
 │ Network.framework (send)         │   (latency)    │  AudioTrack (speakers)             │
 │ system audio → PCM ──────────────│═══ TCP ═══════►│                                    │
 └──────────────────────────────────┘                └────────────────────────────────────┘
      mac/  (Swift)                                       quest/  (Kotlin + C++)
```

## Chapters

| # | Chapter | You'll learn |
|---|---|---|
| 1 | [The big picture](01-big-picture.md) | What a video pipeline is; why compression; frames, codecs, latency |
| 2 | [Setting up](02-setup.md) | Tools, Quest Developer Mode, adb, and fixing a crashing adb |
| 3 | [Capturing and compressing the screen](03-capture-and-encode.md) | ScreenCaptureKit, pixel formats, VideoToolbox HEVC |
| 4 | [A tiny protocol over a USB tunnel](04-protocol-and-transport.md) | Message framing, TCP servers, `adb reverse`, measuring latency on one clock |
| 5 | [The Quest app: receive and decode](05-quest-receiver.md) | Android on the Quest, sockets, MediaCodec, Surfaces |
| 6 | [Measure, don't guess: making it fast](06-measure-and-speed-up.md) | Benchmarks, finding a hidden queue, halving latency |
| 7 | [Many screens and virtual desktops](07-many-screens.md) | One session per connection, Quest windows, virtual displays |
| 8 | [The dark theater: OpenXR from scratch](08-dark-theater.md) | VR frame loop, compositor layers, JNI, controller input, hit testing |
| 9 | [Sound](09-sound.md) | Capturing system audio, muting the Mac, low-latency playback |
| 10 | [Chasing quality](10-quality.md) | Measuring image quality, adaptive resolution, 120 Hz |
| 11 | [Shipping it as open source](11-shipping.md) | Repo hygiene, licenses, releases, testing like a stranger |
| — | [Glossary and further reading](glossary.md) | Every term in one place, and where to go next |

## How to use this guide

- **Read in order.** Each chapter builds on the previous one.
- **Keep the code open next to it.** Every excerpt links to its full file. The excerpts are real code from
  this repository, sometimes trimmed; the linked file is the complete, working version.
- **Do the checkpoints.** Running things and seeing numbers is how this sticks.
- **Use [`tools/fake_quest.py`](../../tools/fake_quest.py).** It pretends to be a headset, so you can
  learn the Mac side and the protocol before touching the Quest.

## How it was built

The project was built in small steps, and each step was checked before the next began:

1. **Make the smallest thing that works end to end.** The first version mirrored one screen into one
   Quest window. Nothing fancy, but every stage of the pipeline existed.
2. **Measure it,** from the first version. The Quest echoes each frame back, so the Mac knows the exact
   delay of every stage (Chapter 4).
3. **Test without the hardware** where possible: a fake Quest, a test pattern, ffmpeg to check the
   video.
4. **When something is wrong, read the logs before guessing.** Chapters 2, 7 and 8 each have a story
   where the log pointed straight at the cause.
5. **Only then add the next feature:** more screens, the theater, sound, then quality.

That loop — build a little, measure, read the evidence, fix — is the most useful thing in this guide,
and it works on any project.
