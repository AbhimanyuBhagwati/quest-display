# 3. Capturing and compressing the screen

**Goal:** a Mac program that grabs the screen and turns it into an HEVC video stream, using the Mac's
hardware.

Files: [`FrameSources.swift`](../../mac/Sources/QuestDisplay/FrameSources.swift) (capture),
[`VideoEncoder.swift`](../../mac/Sources/QuestDisplay/VideoEncoder.swift) (compression),
[`main.swift`](../../mac/Sources/QuestDisplay/main.swift) (startup).

## Step 1: a Swift package

The Mac side is a command-line program built with the Swift Package Manager. The package description is
tiny ([`Package.swift`](../../mac/Package.swift)):

```swift
let package = Package(
    name: "QuestDisplay",
    platforms: [.macOS(.v14)],
    products: [.executable(name: "quest-display", targets: ["QuestDisplay"])],
    targets: [
        .target(name: "VirtualDisplay", path: "Sources/VirtualDisplay"),   // Chapter 7
        .executableTarget(name: "QuestDisplay", dependencies: ["VirtualDisplay"], path: "Sources/QuestDisplay"),
    ]
)
```

`swift build -c release` produces `.build/release/quest-display`. No Xcode project needed.

## Step 2: capture with ScreenCaptureKit

ScreenCaptureKit (macOS 12.3+) is Apple's modern screen-capture API. Its three main pieces:

1. **`SCShareableContent`**: what can be captured (displays, windows, apps).
2. **`SCContentFilter`**: what you want (here, one whole display).
3. **`SCStream`** plus a **`SCStreamConfiguration`**: the capture itself. It calls you back with frames.

```swift
let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
let filter = SCContentFilter(display: content.displays[0], excludingWindows: [])

let config = SCStreamConfiguration()
config.width = width                    // output size in pixels (it scales for us if smaller)
config.height = height
config.minimumFrameInterval = CMTime(value: 1, timescale: 60)   // at most 60 fps
config.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange   // "NV12" — see below
config.colorMatrix = kCVImageBufferYCbCrMatrix_ITU_R_709_2
config.showsCursor = true
config.queueDepth = 5

let stream = SCStream(filter: filter, configuration: config, delegate: self)
try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
try await stream.startCapture()
```

Frames arrive in a delegate method. Here's the key trick (from `ScreenCapturer`):

```swift
func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
    guard type == .screen,
          let pixelBuffer = sampleBuffer.imageBuffer,
          let info = (CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false)
                        as? [[SCStreamFrameInfo: Any]])?.first,
          let rawStatus = info[.status] as? Int,
          SCFrameStatus(rawValue: rawStatus) == .complete     // ← only frames where something changed
    else { return }
    let displayTicks = (info[.displayTime] as? NSNumber)?.uint64Value ?? mach_absolute_time()
    onFrame?(pixelBuffer, HostClock.micros(fromMachTicks: displayTicks))
}
```

- **`.complete` versus `.idle`.** When nothing on screen changed, ScreenCaptureKit reports `.idle` and
  delivers no picture. We skip those, so **an idle desktop costs almost nothing** to encode, send or
  decode. That's good for heat and bandwidth.
- **`displayTime`** is when the frame was actually on screen, in the Mac's `mach_absolute_time` clock. We
  carry it all the way to the Quest and back to measure latency (Chapter 4).

### Pixel formats: why "NV12"?

Screens are RGB, but video codecs work in **YUV**:

- **Y** is brightness (luma).
- **U and V** are colour (chroma).

Our eyes see detail mostly in brightness, so **4:2:0** formats store colour at half resolution in each
direction. That saves half the data with little visible loss. **NV12** (`420YpCbCr8BiPlanar`) is 4:2:0
with Y in one plane and U/V interleaved in a second. It's what the hardware encoder wants, and asking
ScreenCaptureKit for it directly avoids a conversion step.

### Permission

Screen capture needs **Screen & System Audio Recording** permission. A command-line program doesn't get
its own entry in System Settings: macOS attributes it to the app that started it, i.e. your terminal.

### 🐛 What went wrong: `CGS_REQUIRE_INIT`

The first multi-screen version crashed at startup with:

```
Assertion failed: (did_initialize), function CGS_REQUIRE_INIT, file CGInitialization.c
```

**What it means.** Some CoreGraphics calls need a connection to the *window server*. Apps get one
automatically; a command-line tool doesn't. The first display lookup ran on a background thread, before
any connection existed.

**The fix is one line at the top of `main.swift`,** which connects on the main thread:

```swift
_ = CGMainDisplayID()
```

## Step 3: video compression 101

Before the encoder code, three ideas.

1. **Frame types.**
   - **I-frame (key frame):** the complete picture. Big, but decodable on its own.
   - **P-frame:** only the differences from the previous frame. Small.
   - **B-frame:** also looks at a *future* frame. Smaller still, but the encoder has to wait for that
     future frame, which **adds latency.** We turn B-frames off.
2. **Rate control.** The encoder decides how many bits each frame gets to hit a target *bitrate*.
   Apple's **low-latency rate control** keeps every frame's size even, so no frame is huge and slow to
   send.
3. **Codecs.** **HEVC (H.265)** gives roughly the same quality as **H.264** at about half the bitrate.
   Both the Mac and the Quest encode and decode it in hardware.

## Step 4: VideoToolbox, the hardware encoder

VideoToolbox is Apple's low-level video API. You create a *compression session*, set properties, then
feed it frames.

```swift
var spec: [CFString: Any] = [
    kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder: true,   // the media engine, not the CPU
    kVTVideoEncoderSpecification_EnableLowLatencyRateControl: true,             // even frame sizes, low delay
]
var session: VTCompressionSession?
VTCompressionSessionCreate(allocator: nil, width: Int32(width), height: Int32(height),
                           codecType: kCMVideoCodecType_HEVC, encoderSpecification: spec as CFDictionary,
                           imageBufferAttributes: nil, compressedDataAllocator: nil,
                           outputCallback: nil, refcon: nil, compressionSessionOut: &session)

set(kVTCompressionPropertyKey_RealTime, kCFBooleanTrue)                  // live source: don't fall behind
set(kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse)     // no B-frames
set(kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_HEVC_Main_AutoLevel)
set(kVTCompressionPropertyKey_AverageBitRate, NSNumber(value: 30_000_000))
set(kVTCompressionPropertyKey_ExpectedFrameRate, NSNumber(value: 60))
set(kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, NSNumber(value: 10))  // key frames on demand, mostly
// …and tag the colours as Rec.709, so the decoder interprets them correctly
VTCompressionSessionPrepareToEncodeFrames(session!)
```

Encoding one frame, with a closure that receives the compressed result:

```swift
VTCompressionSessionEncodeFrame(session, imageBuffer: pixelBuffer,
                                presentationTimeStamp: CMTime(value: CMTimeValue(ptsUs), timescale: 1_000_000),
                                duration: .invalid, frameProperties: properties, infoFlagsOut: nil) { status, _, sampleBuffer in
    guard status == noErr, let sampleBuffer else { return }
    self.emit(sampleBuffer, ptsUs: ptsUs)
}
```

To force a key frame (for example, when a new viewer connects), pass
`[kVTEncodeFrameOptionKey_ForceKeyFrame: true]` as `frameProperties`.

### From Apple's format to Android's: AVCC to Annex-B

A compressed frame is a list of **NAL units** (the codec's packets). There are two ways to lay them out:

- **AVCC** (Apple's) puts a 4-byte *length* before each NAL unit.
- **Annex-B** (what Android's decoders want) puts a *start code* `00 00 00 01` before each one.

So we rewrite the lengths as start codes:

```swift
while offset + nalLengthSize <= bytes.count {
    var nalSize = 0
    for i in 0..<nalLengthSize { nalSize = nalSize << 8 | Int(bytes[offset + i]) }   // big-endian length
    offset += nalLengthSize
    out.append(contentsOf: [0, 0, 0, 1])                                             // start code instead
    out.append(contentsOf: UnsafeRawBufferPointer(rebasing: bytes[offset..<offset + nalSize]))
    offset += nalSize
}
```

**Parameter sets.** The decoder needs a few small NAL units before it can decode anything: **VPS, SPS and
PPS**, which hold the resolution, profile and so on. Apple keeps them in the sample's *format
description*, not in the frame. We pull them out with `CMVideoFormatDescriptionGetHEVCParameterSetAtIndex`
and send them with every key frame.

### Frames never wait in line

`encode()` keeps only **the newest** frame waiting while the encoder is busy, and never queues more. It
looks like a small detail, but it halved our latency, and finding it is the story of Chapter 6.

## ✅ Checkpoint

```bash
cd mac && swift build -c release
.build/release/quest-display --test-pattern --port 28299
```

`--test-pattern` generates frames itself, so it needs no permission. Keep it running. In Chapter 4
you'll connect a fake Quest to it and check the video with ffmpeg.

## Exercises

1. Remove `config.pixelFormat` so ScreenCaptureKit delivers BGRA. What does the encoder need to do
   differently? (VideoToolbox converts it for you, at some cost.)
2. Set `AllowFrameReordering` to `true` and watch the latency in the status line. Why does it change?

Next: [4. A tiny protocol over a USB tunnel →](04-protocol-and-transport.md)
