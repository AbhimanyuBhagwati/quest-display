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

### The encoder's "fast" setting

Turning off **both** low-latency rate control and `RealTime` lets the media engine run at full clock.
Either one alone barely helps, which is why the table above missed it. Measured with a stand-alone
benchmark: one frame in flight, as in the app, 180–240 frames, M3 Max.

| Size | Content | Low-latency, real-time (text setting) | Standard RC, not real-time (fast setting) |
|---|---|---|---|
| 1920×1246 | panning photo + grain | 70 fps, 11.8 ms, 42.6 dB | **121 fps, 5.8 ms**, 41.9 dB |
| 2560×1662 | panning photo + grain | 48 fps, 20.3 ms, 42.8 dB | **82 fps, 11.0 ms**, 42.1 dB |
| 2560×1662 | scrolling code | 49 fps, 20.3 ms, 53.8 dB at 10 Mbps | 81 fps, 10.8 ms, 53.1 dB at 62 Mbps |
| 2880×1870 | scrolling code | 40 fps, 23.5 ms, 54.6 dB at 9 Mbps | 68 fps, 12.9 ms, 57.6 dB (worst frame 50.7) |
| 3600×2338 | scrolling code | 28 fps, 35.2 ms, 55.5 dB at 8 Mbps | 38 fps, 28.4 ms, 50.2 dB (worst frame 43.4) |

The dB figures are luma PSNR of the decoded output against the source.

- **On video the two settings look the same** (within 0.6 dB), and the fast one is 1.7× quicker. Movie
  mode and every motion encoder use it.
- **On text, low-latency rate control is the better encoder.** It gets the same or higher quality from a
  quarter of the bits, and is steadier frame to frame. Still frames keep it.
- **Two concurrent sessions each ran faster than one alone** (2560: 64 fps each at 12.6 ms). That's the
  same clock effect, not parallelism.
- **Neither setting holds frames back** (each frame comes out before the next is submitted).
  `MaxFrameDelayCount` and "prioritize speed" are refused (-12900) with low-latency rate control.
- **Key frames are no bigger on the fast setting** (120–400 KB), so switching sizes doesn't stall the link.

### Movie and Coding modes

The theater asks the Mac for one of two encodings for every screen (HELLO's profile):

| | Movie | Coding |
|---|---|---|
| Still | 2560 wide, fast setting | Native, low-latency, 3 refinement passes |
| In motion | Same (one size, no switching) | 2880 wide, fast setting (~60 fps) |
| Headset | Vivid colour, no sharpening, 120 Hz | Sharpening, exact colour, 120 Hz |

**Films don't gain from 120 fps capture.** A film has 24 frames a second and a video at most 60, so
capturing faster only repeats frames. What makes motion smooth is showing every frame for the same
length of time. 120 Hz divides evenly by 24, 30 and 60, while 72 Hz doesn't fit 30 or 60, and 90 Hz
doesn't fit 24 or 60. Movie mode's job is to never drop one of those frames. The desktop does gain:
scrolling, dragging and the pointer run at up to 120 fps.

### All out: 120 fps, up to 160 Mbps, decoder at full clock

Capture runs at up to 120 fps: the MacBook's ProMotion screen, and virtual desktops created at 120 Hz.
Bitrate scales with size and frame rate up to 160 Mbps, the Quest 3 decoder's rated maximum. The Quest
decoder is configured with `KEY_OPERATING_RATE = Short.MAX_VALUE`, which runs it at full clock instead
of "just fast enough" for the frame rate.

Measured live, with the main display (3024×1964) streamed in Movie mode at 2560×1662:

| | 60 fps, ≤100 Mbps, decoder at default clock | 120 fps, ≤160 Mbps, decoder at full clock |
|---|---|---|
| Scrolling, dragging | 50–58 fps; latency 17–30 ms, p95 up to 60–85 ms above 100 Mbps | **87–111 fps** at 110–167 Mbps; latency **17–22 ms**, p95 27–30 ms |
| Quest decode of a large frame | ~19–20 ms | **8–10 ms** |
| 24 fps film | latency 35–40 ms (p95 45–60), decode ~20 ms, 35–55 Mbps | latency **24–30 ms** (p95 28–34), decode 11–15 ms, 50–80 Mbps |

- **Decode time follows frame size,** and the decoder's clock sets the rate: ~50 ms per MB of
  frame at the default clock, about half that at full clock.
- **The fast setting overshoots its target** in bursts (up to ~245 Mbps for a second). That raised p95
  latency (~67–78 ms) for a moment, with no lost frames.
- **The headset runs at `SUSTAINED_HIGH`** (CPU 1920 MHz, GPU 545 MHz instead of 691/285 at
  `POWER_SAVINGS`). The Quest's share of the latency dropped by 1–3 ms: small desktop updates 4.3–5.0 ms
  instead of 5.8–6.0 (end to end 10.7–12.5 ms), and a 24 fps film 21.6–26 ms end to end instead of 24–30.
  `BOOST` is for short bursts and gets throttled, so it isn't used.
- **The compositor holds 120 Hz** at either level. It reports a one-frame tear every 5–8 s in every
  configuration measured, and stale frames (the theater late with a frame) only in the first 2 s
  after launch.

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

- **Refresh rate:** Horizon OS offers an app only the refresh rates of the headsets listed in its
  manifest's `com.oculus.supportedDevices`. Without it, build 210 offers only 72 Hz and refuses 90 or
  120 ("display refresh rate unsupported"). With `quest3` listed it offers 72, 80, 90, 96, 100, 120,
  144, 180, 200 and 207. (Build 207 listed nothing, but honoured a direct request for 120.) The theater
  asks for exactly the rate pressed and follows `XR_TYPE_EVENT_DATA_DISPLAY_REFRESH_RATE_CHANGED_FB`.
  Asking for 144 left the display at 90, so the menu stops at 120.
- **Colour space:** the Quest 3 reports Rec.709 as its native colour space (`XR_FB_color_space`), the same
  primaries as the Mac's sRGB content.

## Brightness and colour

Screens looked darker than on the Mac. A test chart (11 grey steps, 11 colours) was measured from headset
screenshots, against an exact grey ramp drawn by the GPU straight into a layer, with no video involved.

| Grey step | 0 % | 10 % | 20 % | 30 % | 50 % | 70 % | 90 % | 100 % |
|---|---|---|---|---|---|---|---|---|
| Exact | 0 | 26 | 51 | 77 | 128 | 179 | 230 | 255 |
| GPU-drawn, no video | 0 | **0** | **0** | 41 | 112 | 169 | 222 | 249 |
| Video, before (Rec.709 capture) | 0 | **0** | **0** | 56 | 119 | 172 | 223 | 246 |
| **With the fix** | 3 | 27 | 52 | 77 | 128 | 179 | 231 | 255 |

- **The headset darkens everything it composites.** In linear light, output ≈ 0.988 × input − 0.051, so
  everything under ~5 % of white is black. That includes macOS dark-mode greys, the theater's own menu and
  the GPU-drawn ramp. Brightness was at maximum (255), so that isn't the cause.
- **Fix:** screens and the menu get `XR_KHR_composition_layer_color_scale_bias` with scale 1.012 and bias
  0.051, the exact inverse. Black stays black, and every grey comes back within 1–3 levels. To re-tune for
  another headset or OS: `adb shell setprop debug.questdisplay.lift 0.051` (and `…gain`), then restart the
  theater.
- **Capture in sRGB:** asking ScreenCaptureKit for Rec.709 (`itur_709`) re-encoded every tone (10 % grey
  became 37/255). sRGB is exact.
- **Transfer tag:** the stream stays tagged Rec.709. Tagged that way (or untagged), the Quest shows the
  pixels as they are. An sRGB tag makes it brighten them.
- **Vivid (default):** the theater declares its screens Display P3 (`xrSetColorSpaceFB`), so the
  compositor stretches sRGB colours out to the panel's gamut. Greys stay neutral. Sky blue
  (89, 153, 230) shows as (65, 156, 237), skin (230, 179, 140) as (240, 177, 134), and orange
  (255, 128, 0) as (255, 119, 1). **Accurate** in the menu shows them exactly.
- **Tried and ruled out:** P3 *capture*, shown as sRGB, desaturates (red becomes 234, 51, 34).
  Full-range video plus an sRGB tag over-brightens the highlights (90 % grey became 244).

## Rooms

The theater's surroundings, measured on a Quest 3 at 120 Hz, with no screens open unless noted. TW is the
compositor's GPU time per frame.

| Room | Frame rate | App GPU time | Compositor (TW) | GPU busy |
|---|---|---|---|---|
| Dark room | 120 | 0.46 ms | 0.91 ms | 19 % |
| Starry | 120 | 0.40 ms | 1.96 ms | 31 % |
| Library | 120 | 0.29 ms | 2.0 ms | 30 % |
| Cinema, a screen playing on its stage | 120 | 0.2–0.3 ms | 3.1–3.6 ms | 43–49 % |
| Cinema drawn live (the old way, now a fallback) | **108** | 8.0 ms | 0.90 ms | 97 % |

The GPU stayed at its lowest clock (285 MHz) for the Dark room, Starry and the live cinema. The Cinema row
includes the streamed screen and the screen's light, with the GPU at 492 MHz.

- **Pre-rendered rooms** (every room but the Dark room) are two static cube layers, one per eye, with 2560²
  faces. The app draws nothing for them. The compositor samples them for about 1 ms a frame, and they
  hold 2 × 151 MB of GPU memory while shown.
- **The Cinema's screen light** is two more cube layers, added over the room while a picture plays on the
  big screen (see `quest/environments/README.md`). They hold another 2 × 151 MB.
- **The live cinema** is drawn by the app every frame. That takes the whole GPU, and it drops frames. It is
  only used if the pre-rendered Cinema can't be shown.
- **Loading a room:** both eyes' JPEGs (3–10 MB each) decode at once on two cores in 1.7–1.8 s; the
  Cinema's four (its screen's light too) in 2.6 s. The faces then
  upload one per frame over 12 frames (2–6 ms each), so the picture keeps its full frame rate. One stall of 3–4
  frames remains when the compositor first shows the new layers.
- **Freeing the decoded images took 1.2 s.** Each is 150 MB. When that ran on the render thread, the room
  froze for over a second, twice per load. Now it runs on a thread of its own.
- **Switching rooms never waits.** A room still decoding when another is chosen is dropped once its decode
  finishes.

## Sound

- **Capture:** ScreenCaptureKit captures system audio before the output device, so it keeps capturing
  while the Mac's speakers are muted. That's what lets the Quest play it instead.
- **Format and pacing:** 48 kHz stereo, 16-bit, in 20 ms chunks (~1.5 Mb/s). The Quest keeps ~40 ms
  buffered and drops a chunk rather than fall more than 80 ms behind.
