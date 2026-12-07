# 10. Chasing quality

**Goal:** make the screens as sharp as possible, and learn how to *measure* sharpness instead of arguing
about it.

Files: [`AdaptiveEncoder.swift`](../../mac/Sources/QuestDisplay/AdaptiveEncoder.swift),
[`VideoDecoder.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/VideoDecoder.kt),
[docs/PERFORMANCE.md](../PERFORMANCE.md).

## What limits sharpness?

Going along the pipeline:

1. **Resolution.** How many pixels we send.
2. **Compression.** Artifacts around sharp edges like text.
3. **Colour subsampling.** 4:2:0 stores colour at half resolution (Chapter 3).
4. **Filtering.** How the Quest scales our picture to the size it appears.
5. **The headset itself.** A Quest 3 shows about **25 pixels per degree** of your view. A screen covering
   50° of your view gets only ~1250 real display pixels across, whatever you send.

## Measuring image quality

Two standard scores compare a picture with the original:

- **PSNR** (peak signal-to-noise ratio, in dB): higher is better. ~30 dB is visibly soft on text; 45+ dB
  is near-perfect.
- **SSIM** (structural similarity, 0–1): closer to 1 is better. It tracks human perception better than
  PSNR.

ffmpeg computes both. The benchmark:

1. **Render a test screen:** 3200×2000, full of code and prose, light and dark, with coloured syntax.
2. **Encode it with the app's own encoder** at different widths, including a scroll, then the picture
   holding still.
3. **Decode it with ffmpeg and score it:**

```bash
ffmpeg -i decoded.png -i original.png -filter_complex \
  "[0:v]scale=1250:780:flags=lanczos,format=gray[a];[1:v]scale=1250:780:flags=lanczos,format=gray[b];[a][b]ssim" -f null -
```

**The key insight is in that command.** Our first scoring compared pictures at *full* resolution. By that
measure, only native resolution looked good. But **the headset can't show full resolution.** So we
downsample both images to what the Quest actually shows (1250 px across a 50° screen) and compare
*that*:

| Stream | 50° screen | 80° screen |
|---|---|---|
| 1600 wide (the first default) | SSIM 0.962 / 24.4 dB | 0.922 / 21.7 dB |
| 2560 wide | 0.997 / 35.8 dB | 0.991 / 31.6 dB |
| native (3200) | 0.9999 / 52.7 dB | 0.9997 / 51.0 dB |

- **1600 really was soft.**
- **2560 is very good.**
- **Native is perfect,** and it matters most for big screens and small text.
- **Bitrate barely mattered for text.** 30 and 60 Mbps scored the same.
- **Colour subsampling didn't matter either.** At native resolution the colour detail is still wider
  than the headset can show.

**Lesson: measure the thing the user actually experiences.** A metric at the wrong resolution would have
sent us chasing the wrong fix.

## The trade-off, and the design that avoids it

Chapter 6 found the Mac can't encode native resolution at 60 fps (~35 fps), but 2560 does 60 fps easily.
What matters differs with what you're doing:

- **When the screen is still** (reading, typing), sharpness matters and frame rate doesn't.
- **When it moves** (scrolling, video), smoothness matters and your eye can't resolve fine detail anyway.

So `--quality sharp` does both ([`AdaptiveEncoder.swift`](../../mac/Sources/QuestDisplay/AdaptiveEncoder.swift)):

```swift
// A new captured frame: is this sustained motion? (4+ frames within 100 ms)
recentFrames.append(now)
recentFrames.removeAll { now - $0 > 100_000 }
let next = motion != nil && recentFrames.count >= 4 ? motion! : active
```

```swift
// Every 50 ms: still for 150 ms? Back to full resolution with a key frame, then refine it twice.
guard refinePasses < Self.passes, now - lastFrameUs > Self.pauseUs, let latest else { return nil }
let switched = active !== still
active = still
```

The pieces that make it work:

- **Two encoders:** one at native size, one at 2560 wide. Frames for the motion encoder are scaled with
  `VTPixelTransferSession`, set to *average* the pixels it drops (`kVTDownsamplingMode_Average`), so thin
  text keeps its weight.
- **A key frame on every switch.** A stream can only change size at a key frame.
- **Late frames from the old encoder are dropped.** Frames already in flight on the encoder you switched
  away from would have the wrong size, so the decoder never sees sizes mixed up:
  ```swift
  guard self.lock.withLock({ self.active === encoder }) else { return }
  ```
- **Refinement passes.** Encoding the *same still picture* again adds detail the first quick pass left
  out: +2.7 dB for one extra ~150 KB frame.
- **The Quest decoder switches size without restarting.** Restarting a decoder would flash black every
  time you stopped scrolling. Instead, the Mac first sends **STREAM_INFO** with the largest size it will
  use. The decoder is configured for that size with Android's **adaptive playback**, and later changes
  size in place:
  ```kotlin
  setInteger(MediaFormat.KEY_MAX_WIDTH, capacityWidth)      // from STREAM_INFO
  setInteger(MediaFormat.KEY_MAX_HEIGHT, capacityHeight)
  // later, a CONFIG with a different size: hand over the new parameter sets, same decoder
  ```
  The headset logs `Now 3600x2338 (same decoder)`.

## The display side

- **120 Hz.**
  - **Why:** at 90 Hz a 60 fps stream alternates between 1 and 2 refreshes per frame, and that unevenness
    shows as judder while scrolling. At 120 Hz each frame gets exactly two refreshes.
  - **What went wrong:** `xrEnumerateDisplayRefreshRatesFB` returned an empty list on this Horizon OS
    build, so the theater requests 120 Hz directly.
  - **Checking it:** `adb shell dumpsys SurfaceFlinger` showed a 120 Hz refresh rate (8.33 ms vsync).
- **The compositor's text filter.** `XR_FB_composition_layer_settings` asks for high-quality
  super-sampling when scaling a screen down (Smooth text), optionally with sharpening added (Crisp text).
- **Colour.** `XR_FB_color_space` reports the headset's native colour space. It's Rec.709, the same as the
  Mac's sRGB, so colours were already right. Checking avoided a "fix" that would have done nothing.

## ✅ Checkpoint

```bash
mac/.build/release/quest-display --port 28299 --test-pattern
tools/fake_quest.py --port 28299 --seconds 9
#  0.37s  HEVC 2560×1662      ← the pattern moves for 2 s…
#  2.45s  HEVC 3600×2338      ← …then holds still: full resolution
#  4.35s  HEVC 2560×1662      ← moving again
```

(The test pattern moves for 2 seconds, then holds still for 2, exactly to exercise this.) The native
size you see depends on your Mac's display.

Next: [11. Shipping it as open source →](11-shipping.md)
