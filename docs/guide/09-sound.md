# 9. Sound

**Goal:** the Mac's sound plays through the Quest's speakers, and the Mac's own speakers go quiet
meanwhile.

Files: [`Audio.swift`](../../mac/Sources/QuestDisplay/Audio.swift) (Mac),
[`AudioClient.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/AudioClient.kt) (Quest).

## The plan, and one question to answer first

1. Capture everything the Mac plays.
2. Send it over its own connection (HELLO kind 3).
3. Play it on the Quest with a small, low-latency buffer.
4. Mute the Mac's speakers while that's happening, and restore them afterwards, always.

The question: **if we mute the Mac's speakers, does capture still hear anything?** If muting silenced
the capture too, this plan couldn't work. Rather than guess, we tested it with a 60-line program:

1. Start ScreenCaptureKit audio capture.
2. Mute the output device.
3. Play a system sound (`afplay /System/Library/Sounds/Submarine.aiff`).
4. Measure the captured volume, then restore the mute setting.

```
Captured format: 48000 Hz, 2 ch, 32-bit float, non-interleaved, 960 frames/buffer
RMS captured while muted, during a sound: 0.0368  →  CAPTURE WORKS WHILE MUTED
Mute restored to: false
```

It works: ScreenCaptureKit taps the sound **before** it reaches the output device. **Checking an
assumption with a tiny experiment before building on it** is a habit worth copying.

## Mac: capture with ScreenCaptureKit

The same framework as the picture, with audio switched on. ScreenCaptureKit insists on a picture too, so
we ask for the smallest, slowest one and ignore it:

```swift
let config = SCStreamConfiguration()
config.capturesAudio = true
config.sampleRate = 48_000
config.channelCount = 2
config.excludesCurrentProcessAudio = true      // never capture ourselves
config.width = 2; config.height = 2            // audio only: the tiniest picture…
config.minimumFrameInterval = CMTime(value: 1, timescale: 1)   // …once a second
try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
```

Sound arrives as 32-bit float samples, one buffer per channel ("non-interleaved"), 20 ms at a time. We
convert to what the Quest's player takes directly, 16-bit integers with the channels interleaved (L R L
R …):

```swift
func sample(_ value: Float) -> Int16 { Int16(max(-1, min(1, value)) * 32767) }
for channel in 0..<2 {
    for frame in 0..<frames { out[frame * 2 + channel] = sample(channelData[channel][frame]) }
}
```

Uncompressed stereo is 48,000 × 2 × 2 bytes = **1.5 Mbit/s**, nothing for a USB cable. Compressing it
(AAC, Opus) would only add delay.

## Mac: muting the speakers, safely

Core Audio exposes devices as objects with *properties*. We need two: the **default output device**, and
that device's **mute** property.

```swift
var address = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyMute,
                                         mScope: kAudioDevicePropertyScopeOutput,
                                         mElement: kAudioObjectPropertyElementMain)
AudioObjectGetPropertyData(device, &address, 0, nil, &size, &wasMuted)   // remember the user's setting
var on: UInt32 = 1
AudioObjectSetPropertyData(device, &address, 0, nil, size, &on)          // mute
```

Changing someone's system settings comes with an obligation: **always put them back.** `MacSpeakers`:

- **restores the saved state** when the Quest's audio connection closes;
- **restores it on Ctrl-C,** as the *first* thing the quit handler does, before anything else that
  could fail;
- **restores it on any normal exit,** via `atexit { MacSpeakers.shared.restore() }`;
- **follows the default device.** If you switch to headphones midway, it un-mutes the old device and
  mutes the new one (`AudioObjectAddPropertyListenerBlock` on the default-output property).

## Quest: low-latency playback

```kotlin
AudioTrack.Builder()
    .setAudioAttributes(AudioAttributes.Builder().setUsage(USAGE_MEDIA).setContentType(CONTENT_TYPE_MOVIE).build())
    .setAudioFormat(AudioFormat.Builder().setSampleRate(48_000).setChannelMask(CHANNEL_OUT_STEREO)
                        .setEncoding(ENCODING_PCM_16BIT).build())
    .setTransferMode(AudioTrack.MODE_STREAM)
    .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
    .build()
```

The one design decision is **how much to buffer**:

- **Too little,** and any USB hiccup causes a gap (a click).
- **Too much,** and the sound lags the picture.

So the client waits for **40 ms** of sound before starting, and afterwards **skips a chunk** whenever more
than **80 ms** is queued, so it never drifts behind:

```kotlin
val queuedMs = (framesWritten - track.playbackHeadPosition) * 1000 / sampleRate
if (playing && queuedMs > MAX_QUEUED_MS) return            // behind: drop this chunk to catch up
track.write(data, 0, size, AudioTrack.WRITE_NON_BLOCKING)
```

**One sound stream per app.** Several Quest windows could be open at once, but there should be only one
sound connection. `QuestAudio` counts users: each window calls `acquire()` when it shows and `release()`
when it goes away. The connection opens with the first and closes with the last, and that's when the Mac
restores its speakers.

## 🐛 What went wrong: a capture that stopped, and stayed stopped

While writing this guide, a test showed `Mac audio capture stopped: … application connection being
interrupted`. macOS can interrupt a ScreenCaptureKit capture. When it did:

- **The capture only logged it and carried on,** so the Quest kept waiting for sound that never came.
- **The Mac's speakers stayed muted,** so there was no sound anywhere.

Now `AudioHub` starts a new capture a second later, as long as the Quest is still listening.

Running **two** `quest-display` programs that both capture sound at once triggered this, and also made
the second capture record silence. So stop any other copy before doing the checkpoint below.

## ✅ Checkpoint

First stop any running `quest-display` (Ctrl-C), since two sound captures at once interfere. Then:

```bash
mac/.build/release/quest-display --port 28299 --test-pattern       # terminal 1
tools/fake_quest.py --port 28299 --audio --seconds 5                # terminal 2, while you play something
osascript -e 'output muted of (get volume settings)'                # → true while connected, false after
```

The fake Quest prints the number of chunks (about 50 per second) and the loudest chunk's level, which
is above 0 while something plays.

Next: [10. Chasing quality →](10-quality.md)
