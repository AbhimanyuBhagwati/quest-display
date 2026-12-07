# 1. The big picture

**Goal:** understand what we're building and why it's shaped the way it is, before writing any code.

## The problem

We want the Mac's screen to appear inside a Meta Quest 3, over a USB-C cable.

The obvious idea is a video cable, like plugging in a monitor. That doesn't work:

- **The Quest has no video input.** Its USB-C port carries data and power, not a DisplayPort signal. To a
  Mac, a Quest is a USB device, not a monitor.
- **Meta's wired mode, Quest Link, only runs on Windows,** and it's built for playing PC VR games, not
  for showing a desktop.

So we have to do what every screen-streaming app does: **turn the screen into a video, send the video,
and play it on the other side.** The cable just replaces Wi-Fi as the way the bytes travel.

## The pipeline

Every video stream, from Netflix to FaceTime to this project, is the same five stages:

```
 capture  →  compress  →  transport  →  decompress  →  display
 (Mac)       (Mac)        (cable)       (Quest)        (Quest)
```

| Stage | What it does | Tool on our side |
|---|---|---|
| Capture | Grab the pixels on screen | Apple **ScreenCaptureKit** |
| Compress | Shrink them into a video stream | Apple **VideoToolbox**, HEVC, hardware encoder |
| Transport | Move the bytes to the Quest | TCP over USB with **`adb reverse`** |
| Decompress | Turn the stream back into pixels | Android **MediaCodec**, hardware decoder |
| Display | Show them | An Android window, or an **OpenXR** layer in VR |

Everything else in this guide is detail on top of these five stages.

## Why compress at all?

Let's count. A 16" MacBook Pro screen is 3456×2234 pixels. Each pixel is 4 bytes (blue, green, red,
alpha). At 60 frames per second:

```
3456 × 2234 × 4 bytes × 60 = about 1.85 GB per second
```

A USB 3 link is 5 Gbit/s, about 0.6 GB/s before any overhead. Raw frames simply don't fit. A video
codec like **HEVC** (also called H.265) shrinks that to **about 1–30 Mbit/s** for a desktop, roughly
1000× smaller, because:

- **Most of a desktop doesn't change between frames.** The codec sends only what changed (a *P-frame*,
  "predicted").
- **Now and then it sends a complete picture** (an *I-frame* or **key frame**) that doesn't depend on
  anything before it. A decoder can only start at a key frame.
- **Pixels are stored more cleverly than RGB** (more on this in Chapter 3).

Both computers have **dedicated hardware** for this: the *media engine* in Apple Silicon and the video
block in the Quest's Snapdragon chip. Hardware encoding and decoding is fast and uses little power, which
matters for heat.

## Latency: the number we care about

**Latency** is the delay from something changing on the Mac's screen to your eyes seeing it in the
headset. Every stage adds some:

```
capture ~1 ms → encode 6–30 ms → USB ~2 ms → decode 4–10 ms → display one refresh (8–11 ms)
```

For a desktop, **under ~50 ms feels immediate**; above ~100 ms, typing and moving the mouse feel laggy.
Wi-Fi streaming often lands at 60–100+ ms, with stutter when the radio hiccups. Over the cable we measure
**about 15–35 ms**.

Latency and **throughput** (frames per second) are different things. You can have 60 fps and still be
100 ms behind, if frames queue up somewhere. Chapter 6 is about exactly that.

## Words you'll meet

- **Frame:** one still picture. Video is frames shown quickly one after another.
- **Codec:** the compression scheme (HEVC, H.264), and by extension the hardware or software that does it.
- **Key frame (I-frame):** a complete picture. **P-frame:** only the changes since the last frame.
- **Bitrate:** how many bits per second the compressed stream uses.
- **Resolution:** pixels across × down, e.g. 2560×1662.
- **Compositor:** the part of the Quest's system that assembles everything you see (app windows, VR
  scenes) and sends it to the displays. Chapter 8 hands our video straight to it.
- **OpenXR:** the standard API for writing VR apps. We use it for the dark theater.
- **adb:** Android Debug Bridge, the tool for talking to Android devices, and the Quest is one, over USB.

There's a full [glossary](glossary.md).

## How the code is organised

```
mac/      the Mac side, in Swift. One program: quest-display
quest/    the Quest app, in Kotlin (plus C++ for the VR theater)
scripts/  run.sh (build + run from source), start.sh (run a release), quest-status.sh
tools/    fake_quest.py: a pretend headset for testing the Mac side
docs/     PROTOCOL.md (how the two sides talk), PERFORMANCE.md (measurements), this guide
```

## ✅ Checkpoint

You don't have to code yet. Make sure you could explain these to a friend:

1. Why can't the Quest just be a second monitor over USB-C?
2. What are the five stages of the pipeline, and which computer does each one?
3. Why is compression necessary? What's the difference between a key frame and a P-frame?
4. What's the difference between latency and frames per second?

Next: [2. Setting up →](02-setup.md)
