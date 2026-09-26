# Performance notes

These were measured on a MacBook Pro (M3 Max) and a Meta Quest 3, over a USB 3 (5 Gb/s) link.

## Latency

The Mac measures each frame end to end. The Quest echoes every frame's timestamp once it's on its
display, so capture, encode, USB, decode and display are all timed on one clock.

| Stream | Mac (capture + encode) | USB | Quest (decode + present) |
|---|---|---|---|
| 1600 wide, 60 fps motion | ~5.7 ms | ~2 ms | ~4 ms |
| 2560 wide, 60 fps motion | ~12.5 ms (test pattern) / ~17 ms (scrolling text) | ~2 ms | ~6 ms |
| 3600×2338 native, sparse updates (typing) | ~24–31 ms | ~2 ms | ~10 ms |

- **The headset's display adds one refresh after this:** 8.3 ms at 120 Hz, 11.1 ms at 90 Hz.
- **Frames never queue inside the encoder.** An earlier version let VideoToolbox queue frames whenever it
  fell behind. That made encoding look like a steady ~11.5 ms at every size (which I first mistook for
  macOS power pacing) and grew a 90–110 ms backlog above ~5.5 MP. Now only the newest frame waits while
  the encoder is busy: 1600 wide dropped to 5.7 ms, and big pictures lower their frame rate in motion
  instead of falling behind.
- **Test with the headset on.** A sleeping Quest (`adb shell dumpsys power` → `Asleep`) connects late and
  shows latency spikes.

## Encoder throughput at native resolution

Continuously scrolling text, 60 fps capture, 8 s, M3 Max:

| Setup | Achieved | Encode |
|---|---|---|
| HEVC 3600×2338, low-latency rate control | 33 fps | 39 ms |
| … standard rate control | 36 fps | 36 ms |
| … "prioritize speed" | 33 fps | 39 ms |
| H.264 3600×2338 | 35 fps | 37 ms |
| Two HEVC encoders, one half-frame each | 26 fps | 39 ms |
| **HEVC 2560×1662** | **59 fps** | **17 ms** |
| HEVC 2880×1870 | 54 fps | 27 ms |
| HEVC 2304×1496 | 60 fps | 14 ms |

No encoder setting gets native resolution to 60 fps. Splitting frames across two sessions is slower:
VideoToolbox doesn't run them in parallel. Hence `--quality sharp`: native resolution when still, 2560
wide in motion.

## What the headset actually shows

The benchmark screen is 3200×2000 of text (code and prose, light and dark theme, coloured syntax). It was
encoded with the app's own encoder and decoded with ffmpeg. Both the decoded frame and the original were
then downsampled to the pixels the Quest shows across the screen (~25 per degree) and compared:

| Stream | 50° screen (~1250 px seen) | 80° screen (~2000 px seen) |
|---|---|---|
| 1600 wide | SSIM 0.962 / 24.4 dB | 0.922 / 21.7 dB |
| 2560 wide | 0.997 / 35.8 dB | 0.991 / 31.6 dB |
| 2880 wide | 0.9987 / 39.4 dB | 0.996 / 35.4 dB |
| native (3200) | 0.9999 / 52.7 dB | 0.9997 / 51.0 dB |

- **Resolution matters far more than bitrate.** 30 and 60 Mbps at 2560 scored the same on text.
  Bitrate still scales with picture size (up to 100 Mbps) for video.
- **Refinement passes help at native resolution.** About 150 ms after the picture stops changing, it's
  encoded twice more. That took PSNR from 45.1 to 47.9 dB (at source resolution), for one extra frame of
  ~150 KB.
- **4:2:0 colour isn't the limit.** At native resolution the colour detail is still ~1800 px wide, more
  than the headset resolves across a screen.

## Quest decoder

`c2.qti.hevc.decoder` (Snapdragon XR2 Gen 2):

- **Limits:** up to 8192×8192, 160 Mb/s, and ~7.8 M blocks/s. That's about 8K at 60 fps, so 3600×2338 at
  60 fps is ~20% of it.
- **Adaptive playback:** supported. With `KEY_MAX_WIDTH`/`HEIGHT` set from `STREAM_INFO`, it switches
  between 2560 and native resolution in place.

## Display

- **Refresh rate:** `xrEnumerateDisplayRefreshRatesFB` returns an empty list on Horizon OS build 207.
  Requesting 120 Hz directly still works (the compositor then reports an 8.33 ms vsync).
- **Colour:** the Quest 3 reports Rec.709 as its native colour space (`XR_FB_color_space`), which matches
  the Mac's sRGB content. Colours need no conversion.

## Sound

- **Capture:** ScreenCaptureKit captures system audio before the output device, so it keeps capturing
  while the Mac's speakers are muted. That's what lets the Quest play it instead.
- **Format and pacing:** 48 kHz stereo, 16-bit, in 20 ms chunks (~1.5 Mb/s). The Quest keeps ~40 ms
  buffered and drops a chunk rather than fall more than 80 ms behind.
