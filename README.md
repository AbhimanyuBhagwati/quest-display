# Quest Display

**Use your Meta Quest as monitors for your Mac: over a USB-C cable, free and open source.**

Quest Display streams your Mac's screens, extra virtual monitors and sound to a Meta Quest 3 over the
USB-C cable you already have. It takes about 15–35 ms from your Mac's screen to the headset. Use the
screens as floating Quest windows, or step into a **dark virtual theater** with curved screens you grab,
move and resize. No Wi-Fi, no account, no subscription.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![macOS 14+](https://img.shields.io/badge/macOS-14%2B%20(Apple%20Silicon)-black)
![Meta Quest 3](https://img.shields.io/badge/Meta%20Quest-3-1c1e20)

## Why

Meta's wired PC mode, Quest Link, only works on **Windows**. On a Mac, the options are wireless, which
brings Wi-Fi delay and stutter and a headset that runs warm, and they're often paid. Quest Display uses
the cable instead:

- **Lower, steadier latency.** Frames go straight over USB: no router, no radio interference, no
  playback buffer.
- **Cooler headset.** The Wi-Fi radio does no streaming work. Video is decoded in hardware and handed
  straight to the Quest's compositor, with no extra GPU pass.
- **Free, forever.** MIT licensed. Read it, change it, share it.

## Features

- 🖥 **Your Mac's screens, plus virtual desktops.** Add extra monitors that only exist in the headset.
  macOS treats them like plugged-in displays, so you drag windows onto them.
- 🌙 **Dark theater.** A pitch-black room (or passthrough) with flat or curved screens. Grab them to move,
  pull corners to resize, and use controllers or your hands.
- ✨ **Rooms to work in.** A screening room under a star ceiling, an old library, or a castle great hall:
  path-traced on the Mac as 3D 360° images, so they look photo-real and still run at 120 fps.
- 🪟 **Quest windows.** Or open each screen as a normal floating Quest window.
- 🎬 **Movie and Coding modes.** Movie: every frame (up to 120 fps), vivid colour, and 120 Hz so films
  and videos play without judder. Coding: full native resolution and sharpened text, and still smooth
  while you scroll.
- 🔍 **Sharp when still, smooth in motion.** Full native resolution while you read or type, and a smaller
  picture at up to 120 fps while you scroll. The decoder switches size without a flicker.
- 🔊 **Sound on the Quest.** The Mac's audio plays through the headset's speakers, and the Mac's own
  speakers mute until you're done.
- ⚡ **120 fps, 120 Hz.** The Mac captures at up to 120 fps (scrolling measured at ~90–110 fps), and the
  theater runs at 120 Hz, which 24, 30 and 60 fps video also divide into evenly.
- 🔒 **Private.** The Mac only listens on `127.0.0.1`. The stream goes over the cable, never your network.

## What you need

- **A Mac with Apple Silicon** (M1 or newer), running **macOS 14 Sonoma or later**. Intel Macs are
  untested.
- **A Meta Quest 3.** Quest 3S, Quest Pro and Quest 2 should work but haven't been tested yet.
- **A USB-C cable that carries data**, not a charge-only one. USB 3 is best; USB 2 works, just less
  steadily. Check with `scripts/quest-status.sh`.
- **Developer Mode on the Quest.** It's free: see step 1 below.

## Quick start

1. **Turn on Developer Mode.** Create a free organization at
   [developer.meta.com](https://developer.meta.com/horizon/manage/organizations/). Then, in the Meta
   Horizon phone app, go to **Devices → your headset → Headset settings → Developer Mode** and switch it
   on.
2. **Install adb** (Android's USB tool) on your Mac:
   ```bash
   brew install --cask android-platform-tools
   ```
3. **Download** `quest-display-macos.zip` from the
   [latest release](https://github.com/AbhimanyuBhagwati/quest-display/releases/latest) and unzip it.
4. **Plug in the Quest and put it on.** Accept **"Allow USB debugging?"** and tick *Always allow from
   this computer*. (Not "Allow access to data": that's file transfer.)
5. **Start it** from the unzipped folder:
   ```bash
   ./start.sh --theater
   ```
   The first run installs the Quest app. macOS then asks for **Screen & System Audio Recording**
   permission for your terminal app: allow it in System Settings, restart the terminal, and run the
   command again.

That's it. You're in the dark theater with your Mac's screen in front of you. Run `./start.sh` without
`--theater` to get Quest windows instead. **Quest Display** also appears in the Quest's app library under
*Unknown Sources*.

## Build from source

You'll need:

- **Swift:** Xcode or its command-line tools (`xcode-select --install`).
- **JDK 17–21.**
- **The Android SDK**, with `platform-tools`, `platforms;android-34`, `build-tools;34.0.0`,
  `ndk;28.2.13676358` and `cmake;3.31.6`. The easiest way to get them:
  `brew install --cask android-commandlinetools`, then `sdkmanager` with the SDK in
  `~/Library/Android/sdk`.

```bash
git clone https://github.com/AbhimanyuBhagwati/quest-display.git
cd quest-display
echo "sdk.dir=$HOME/Library/Android/sdk" > quest/local.properties
scripts/run.sh --theater
```

`scripts/run.sh` builds both sides, installs or updates the Quest app, opens the USB tunnel and starts
the Mac side. It takes the same options as `start.sh`.

## Using it

### Dark theater

Your main display and every virtual desktop are fanned out in front of you, with a menu below them.

| Do this | Controllers | Hands |
|---|---|---|
| Point | ray from the controller | ray from the hand |
| Click the menu | trigger | pinch |
| Move a screen | trigger or grip on it (or on the bar under it), then drag. The stick pushes/pulls ↕ and resizes ↔ | fist on it, then move |
| Resize a screen | drag one of its corner brackets | fist on it with both hands, then pull apart or together |
| Close the screen you point at | B / Y | use the menu |
| Minimize / restore the menu | ≡ | click the small Menu tab |

The menu has:

- **Movie / Coding:** how every screen is encoded and shown. The theater remembers your choice.
  - **Movie:** a steady 2560-wide picture that keeps every frame (up to 120 fps), vivid colour, no
    sharpening, 120 Hz.
  - **Coding:** native resolution, refined when the screen is still and 2880 wide while it scrolls,
    sharpened text, exact colour, 120 Hz.
- **Surroundings:** the room around your screens. The theater remembers your choice.
  - **Dark room:** plain black, nothing to distract you.
  - **Starry:** a black screening room under a star ceiling.
  - **Library:** an old wood-panelled library lit by a fire and candles, under a glass roof open to the
    night sky.
  - **Great hall:** a castle hall with long tables, floating candles and a night-sky ceiling.
  - **Cinema:** a red-velvet theater auditorium with candle sconces, under the same star ceiling as
    Starry. Your screen's light falls into the room while a picture plays.
  - **Passthrough:** your real room and keyboard.

  Every room is rendered ahead of time on the Mac as a 3D 360° photo. The headset only has to show it, so
  each holds a steady 120 fps (see [quest/environments](quest/environments/README.md)).
- **Flat / Curved:** curved screens wrap around you.
- **Arrange:** lines every screen up neatly in front of you.
- **Screens:** any display to show, plus **+ Add desktop**.
- **72 / 90 / 120 Hz:** display refresh rate. The modes pick 120. 72 uses the least power, but 30 and
  60 fps video judder on it.
- **Smooth / Crisp text:** sharpening, set by the mode. Try both and keep whichever looks better to you.
- **Vivid colour:** richer colours, a little beyond exact. On in Movie mode, off in Coding mode.

### Quest windows

`./start.sh` (without `--theater`) opens a **picker** window. Tap a display, or **+ Add desktop**, and
each opens in its own Quest window. Grab its bar to move it, or pull a corner to resize it.

### Virtual desktops

Desktops sit to the right of your main display: move the cursor off its right edge to reach Desktop 2,
then Desktop 3. Drag windows onto any of them, and rearrange them in **System Settings → Displays** if you
like. Removing one, or quitting Quest Display, moves its windows back to your other screens.

### Sound

While a Quest window or the theater is open, the Mac's sound plays on the Quest. The Mac's speakers are
muted meanwhile, and come back when you close the screens, the headset sleeps, or you quit (Ctrl-C).
Use `--mac-speakers` to play on both, or `--no-audio` to keep the sound on the Mac.

### Options

| Option | What it does |
|---|---|
| `--theater` | Open the dark theater instead of the picker (`start.sh` / `run.sh` only) |
| `--quality sharp` | Default. Native resolution when still, 2560 wide in motion (up to 120 fps) |
| `--quality native` | Always native resolution (~35 fps in motion) |
| `--quality balanced` | Always 2560 wide |
| `--quality light` | Always 1600 wide: least work (and heat) for the headset |
| `--desktops N` | Start with N virtual desktops |
| `--desktop-size WxH` | Desktop size in points (default 1600x1000). Fewer points = bigger text |
| `--mac-speakers` / `--no-audio` | Where the sound plays |
| `--fps N`, `--bitrate MBPS`, `--codec hevc\|h264` | Encoder settings |
| `--test-pattern` | "Main display" shows a moving test pattern (no screen permission needed) |

The Mac prints a live status line, for example:

```
 60 fps ·  14.1 Mbps · latency 17.1 ms (p95 19.8) = Mac 11.2 + USB 1.9 + Quest 4.0
```

It shows the time from your screen changing to the frame being ready on the Mac, then crossing USB, then
being decoded and shown on the Quest. The headset's display adds one refresh after that.

## How it works

> **Want to learn how it was built?** The [step-by-step guide](docs/guide/README.md) covers screen
> capture, hardware video encoding, the USB protocol, Android decoding, OpenXR, sound and quality
> measurement, from scratch, including what went wrong along the way.

```
 Mac (Swift)                                               Quest (Kotlin + C++/OpenXR)
 ScreenCaptureKit ─► VideoToolbox HEVC ─► TCP ══ USB-C (adb reverse) ══► MediaCodec ─► compositor layer
 system audio ─────► 16-bit PCM ────────► TCP ══════════════════════════► AudioTrack
                        ◄──────────── per-frame ACK (latency) ────────────
```

- **Capture:** ScreenCaptureKit only delivers frames when something changes, so an idle screen costs
  almost nothing.
- **Encoding:** the Apple media engine encodes HEVC with no B-frames. Still pictures use low-latency rate
  control, which is best for text. Motion and Movie mode use a "fast" setting (not real-time), which runs
  the engine at full clock: 2560 wide in ~11 ms instead of ~20. Frames never queue up: while the encoder
  is busy, only the newest frame waits. See [docs/PERFORMANCE.md](docs/PERFORMANCE.md).
- **Adaptive sharpness:** two encoders (native and 2560). A still picture gets a native key frame plus two
  refinement passes. The Quest decoder is set up for the largest size and switches in place.
- **Transport:** `adb reverse` makes the Mac's `127.0.0.1:28200` reachable from the Quest over USB. Each
  screen, the picker and the audio each get their own connection. See [docs/PROTOCOL.md](docs/PROTOCOL.md).
- **Theater:** native OpenXR. Each screen is an Android-surface swapchain that the hardware decoder writes
  into directly. The compositor shows it as a quad or cylinder layer, with high-quality super-sampling.
  The app itself only draws the floor grid and controller rays.
- **Virtual desktops:** CoreGraphics' `CGVirtualDisplay`, the same private API BetterDisplay and DeskPad
  use.
- **Brightness:** the Quest darkens everything it shows (≈5 % is subtracted, so dark greys turn black). The
  theater adds exactly that back to each screen, so macOS dark mode keeps its greys. The capture is sRGB,
  matching the Mac's UI.

Measurements, benchmarks and the ideas that were tried and ruled out are in
[docs/PERFORMANCE.md](docs/PERFORMANCE.md).

## Troubleshooting

- **"USB debugging isn't allowed yet":** the Quest shows two look-alike prompts. You need
  **"Allow USB debugging?"**, which shows your Mac's key fingerprint and may be waiting in the
  notifications panel. If it never appears, restart the headset with the cable plugged in and put it on
  straight away.
- **adb keeps restarting ("daemon not running; starting now"):** some adb versions crash on macOS in
  their libusb backend, which also cancels the approval prompt. The scripts set `ADB_LIBUSB=0` to avoid
  it. Do the same in your shell (`export ADB_LIBUSB=0`) if you run adb yourself.
- **Black screen, "Waiting for your Mac…":** the Mac side isn't running, or the tunnel was lost. Run
  `./start.sh` (or `scripts/run.sh`) again.
- **Screen Recording error:** allow your terminal in **System Settings → Privacy & Security → Screen &
  System Audio Recording**, then restart the terminal.
- **"The app is damaged" or "can't be opened":** macOS quarantines downloaded programs. `start.sh` clears
  this for `quest-display`. If you run it directly, use `xattr -d com.apple.quarantine quest-display`.
- **Installing the Quest app fails with "signatures don't match":** you have a build from somewhere else
  installed. Run `adb uninstall dev.questdisplay.receiver` and try again.
- **"Address already in use":** another `quest-display` is still running. Stop it with Ctrl-C.
- **"macOS wouldn't create a desktop":** virtual desktops rely on a private macOS API that an update
  could change. macOS also refuses while the Mac's screens are asleep.
- **Copy-protected video (Netflix, Apple TV+ …) shows black:** macOS blocks capturing it. Use those
  services' own Quest apps instead.
- **USB link speed, battery and heat:** `scripts/quest-status.sh --watch`.

## Project layout

```
mac/       Swift package: the Mac side (quest-display)
             Server → one Session per connection · AdaptiveEncoder → VideoEncoder (VideoToolbox)
             FrameSources (ScreenCaptureKit) · Desktops (virtual displays) · Audio (capture + speaker mute)
quest/     Android app for the Quest
             PickerActivity + StreamActivity (Quest windows) · TheaterActivity + TheaterMenu
             StreamClient → VideoDecoder (MediaCodec) · AudioClient (AudioTrack)
             cpp/: the theater's OpenXR room, input and compositor layers
           environments/: Blender scenes for the pre-rendered rooms (render.sh, fetch_textures.py)
scripts/   run.sh (build + run from source) · start.sh (run a release) · quest-status.sh
tools/     fake_quest.py: a pretend headset for testing the Mac side without a Quest
docs/      guide/ (how it was built, step by step) · PROTOCOL.md (wire format) · PERFORMANCE.md
```

## Roadmap

- Menu-bar app for the Mac; connect automatically when the Quest is plugged in
- Use the Quest controllers as a mouse
- Brightness and contrast controls for long sessions in the dark room
- Testing and fixes for Quest 3S, Quest Pro, Quest 2 and Intel Macs

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © 2026 Abhimanyu Bhagwati.

Quest Display is an independent project, not affiliated with or endorsed by Meta or Apple. *Meta Quest*
is a trademark of Meta Platforms, Inc.; *Mac* and *macOS* are trademarks of Apple Inc.
