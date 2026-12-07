# 5. The Quest app: receive and decode

**Goal:** an app on the Quest that connects to the Mac, decodes the video in hardware, and shows it in a
window.

Files, all in [`quest/app/src/main/`](../../quest/app/src/main):

- [`AndroidManifest.xml`](../../quest/app/src/main/AndroidManifest.xml)
- [`StreamActivity.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/StreamActivity.kt): the window
- [`StreamClient.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/StreamClient.kt): the network
- [`VideoDecoder.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/VideoDecoder.kt): decoding

## An Android app that the Quest shows as a window

The Quest shows a normal Android **Activity** as a floating, resizable **panel**. No VR code is needed
for that. The project is a standard Gradle Android app:

- `quest/settings.gradle.kts`, and `quest/build.gradle.kts` with the plugin versions.
- `quest/app/build.gradle.kts` with the app itself: `minSdk = 32`, since the Quest 3 runs Android 12L or
  newer.

The manifest needs the `INTERNET` permission, because even a socket to `127.0.0.1` counts. It also gives
the panel a default size:

```xml
<uses-permission android:name="android.permission.INTERNET" />
<activity android:name=".StreamActivity" android:resizeableActivity="true" …>
    <layout android:defaultWidth="1280dp" android:defaultHeight="800dp" android:gravity="center" />
</activity>
```

Build, install and launch from the terminal:

```bash
cd quest && ./gradlew assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n dev.questdisplay.receiver/.PickerActivity
```

## Step 1: a Surface to draw on

Decoded video must land somewhere. On Android that's a **`Surface`**: a queue of image buffers that the
system displays. A **`SurfaceView`** gives the window one. We size it to keep the video's aspect ratio
(letterboxing instead of stretching):

```kotlin
override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
    val maxWidth = MeasureSpec.getSize(widthMeasureSpec)
    val maxHeight = MeasureSpec.getSize(heightMeasureSpec)
    var width = maxWidth
    var height = (maxWidth.toLong() * videoHeight / videoWidth).toInt()
    if (height > maxHeight) { height = maxHeight; width = (maxHeight.toLong() * videoWidth / videoHeight).toInt() }
    setMeasuredDimension(width, height)
}
```

When the Surface is ready (`surfaceCreated`), we start the network client with it.

## Step 2: the network client

`StreamClient` is a background thread, because Android forbids network work on the UI thread. It runs a
**reconnect loop**: if the Mac isn't running yet, or restarts, it simply tries again every half second.

```kotlin
while (running) {
    try {
        Socket().use { s ->
            s.tcpNoDelay = true
            s.connect(InetSocketAddress("127.0.0.1", PORT), 1000)   // adb reverse carries this to the Mac
            output = s.getOutputStream()
            write(helloMessage(kind, target))
            receive(DataInputStream(BufferedInputStream(s.getInputStream(), 1 shl 16)))
        }
    } catch (e: IOException) { /* not up yet, or it went away */ }
    finally { decoder.release() }
    if (running) SystemClock.sleep(500)
}
```

`receive()` is the message loop from Chapter 4. CONFIG goes to `decoder.configure(...)` and FRAME goes to
`decoder.decode(...)`.

## Step 3: hardware decoding with MediaCodec

**MediaCodec** is Android's interface to the hardware video decoder. Given a Surface, it decodes
**straight into the display buffers**, so the pixels never pass through our code and there's no copy.

```kotlin
val decoder = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_VIDEO_HEVC)
val format = MediaFormat.createVideoFormat(mime, width, height).apply {
    setInteger(MediaFormat.KEY_PRIORITY, 0)                       // real-time
    setInteger(MediaFormat.KEY_LOW_LATENCY, 1)                    // don't hold frames back (if supported)
    setInteger("vendor.qti-ext-dec-low-latency.enable", 1)        // Qualcomm's own switch for the same
}
decoder.setCallback(callback, handler)      // asynchronous mode: MediaCodec calls us
decoder.configure(format, surface, null, 0)
decoder.start()
```

MediaCodec works with two sets of buffers:

- **Input buffers** are empty slots for compressed data. MediaCodec announces free slots with
  `onInputBufferAvailable`; we keep their indices in a queue, fill one per frame, and hand it back with
  `queueInputBuffer`.
- **Output buffers** are decoded pictures. `onOutputBufferAvailable` fires for each one, and we release it
  **to the Surface** straight away:

```kotlin
override fun onOutputBufferAvailable(mc: MediaCodec, index: Int, info: MediaCodec.BufferInfo) {
    mc.releaseOutputBuffer(index, System.nanoTime())     // show it at the next screen refresh: no waiting
    val arrived = arrivalNs.remove(info.presentationTimeUs) ?: return
    onRendered(info.presentationTimeUs, ((SystemClock.elapsedRealtimeNanos() - arrived) / 1000).toInt())
}
```

`onRendered` sends the ACK back to the Mac (Chapter 4). It includes how long the frame spent on the
Quest.

**The parameter sets go first.** Before the first frame, we queue the VPS/SPS/PPS from CONFIG as a
special buffer marked `BUFFER_FLAG_CODEC_CONFIG`, so the decoder knows the stream's format.

**Why no playback buffer?** A video player normally buffers a second or more to play smoothly. We have
the opposite goal: show each frame the moment it's decoded. A late frame is better shown late than
queued behind others.

## ✅ Checkpoint

Run `scripts/run.sh` (it does everything above for you), pick **Main display** in the headset, then:

```bash
adb logcat -s QuestDisplay
# → Decoding 2560x1662 with c2.qti.hevc.decoder …
```

- **The Mac's status line** now shows real numbers, e.g. `latency 17.1 ms = Mac 11.2 + USB 1.9 + Quest
  4.0`.
- **The Quest window** shows its own status: the stream size, fps and decode time. Tap it to hide.

## 🐛 A lesson: find out what the display really has

Early on, every stream was 2560×1600. Then we **read the window's actual pixel size back from the
headset.** Without looking inside it, we dumped the UI's text over adb:

```bash
adb shell uiautomator dump /sdcard/ui.xml && adb shell cat /sdcard/ui.xml
# → "USB · 2560×1600 HEVC → panel 1600×1000 · 60 fps · decode 6.3 ms"
```

The panel was only **1600×1000**. More than half the pixels were being decoded and then thrown away,
costing time and heat. Streaming at the panel's size cut decode time from 6.3 to 4.0 ms. (Chapter 10
shows that the *theater* is different: there, extra pixels do help.)

**Lesson: measure what the far end actually does with your data before tuning the near end.**

## Exercises

1. Remove `KEY_LOW_LATENCY` and the vendor key. Does the "Quest" part of the latency change?
2. Replace `System.nanoTime()` in `releaseOutputBuffer` with `true`. What does the Android documentation
   say that does differently?

Next: [6. Measure, don't guess: making it fast →](06-measure-and-speed-up.md)
