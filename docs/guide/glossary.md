# Glossary and further reading

## Glossary

| Term | Meaning |
|---|---|
| **adb** | Android Debug Bridge: the command-line tool for talking to Android devices (the Quest) over USB |
| **`adb reverse`** | Makes a TCP port on the Mac reachable from the device's own `127.0.0.1`, through the USB connection |
| **Adaptive playback** | An Android decoder feature: change resolution mid-stream without restarting the decoder |
| **Annex-B / AVCC** | Two ways to lay out a compressed video frame's NAL units: with start codes (`00 00 00 01`) or with length prefixes |
| **Bitrate** | Bits per second of compressed video |
| **B-frame** | A frame predicted from a *future* frame too. Smaller, but adds delay, so we don't use them |
| **Chroma subsampling (4:2:0)** | Storing colour at half resolution, since eyes see detail mostly in brightness |
| **Codec** | A compression scheme (HEVC, H.264), or the hardware or software implementing it |
| **Compositor** | The Quest system component that combines all layers and windows into the final image for each eye |
| **Composition layer** | Something submitted to the compositor each frame: a projection (3D render), quad (flat), cylinder (curved) or passthrough |
| **CSD / parameter sets** | VPS, SPS and PPS: small NAL units describing the stream (size, profile); a decoder needs them first |
| **Frame** | One still picture of a video |
| **HEVC (H.265)** | The video codec we use: about twice as efficient as H.264, and hardware-accelerated on both ends |
| **Hit testing** | Finding what a ray (or mouse) points at: ray–plane or ray–cylinder intersection |
| **I-frame / key frame** | A complete picture that decodes on its own. Decoders start (and switch size) at one |
| **JNI** | Java Native Interface: how Kotlin/Java and C++ call each other |
| **Latency** | Delay from a change on the Mac's screen to it reaching the headset |
| **Low-latency rate control** | Apple's encoder mode that keeps frame sizes even, so no frame is slow to send |
| **MediaCodec** | Android's API for hardware video encoding and decoding |
| **NAL unit** | A packet of a compressed video stream |
| **NV12** | A 4:2:0 pixel format: a brightness plane, plus a half-size plane of interleaved colour |
| **OpenXR** | The Khronos standard API for VR/AR apps |
| **P-frame** | A frame that stores only changes since the previous one |
| **Passthrough** | The headset's cameras showing your real surroundings |
| **Prefab** | Android's way of shipping native (C/C++) libraries in Maven packages, usable from CMake |
| **PSNR / SSIM** | Image-quality scores comparing a picture to the original. Higher is better; SSIM tracks perception better |
| **PTS** | Presentation timestamp: when a frame is meant to be shown. We use the Mac-screen time, to measure latency |
| **Quaternion** | A 4-number representation of a 3D rotation, used for poses in OpenXR |
| **Reference space** | An OpenXR coordinate system: `LOCAL` is fixed in the room, `VIEW` follows your head |
| **ScreenCaptureKit** | Apple's screen and audio capture framework |
| **Session state** | OpenXR's lifecycle: idle → ready → synchronized → visible → focused |
| **Surface** | An Android queue of image buffers that something displays; decoders can render straight into one |
| **Swapchain** | A ring of images an OpenXR app gives the compositor. A *surface swapchain* exposes one as an Android Surface |
| **`TCP_NODELAY`** | Turns off TCP's batching of small writes, so each message goes out immediately |
| **Virtual display** | A software monitor (`CGVirtualDisplay`) that macOS treats like a real one |
| **VideoToolbox** | Apple's low-level API for hardware video encoding and decoding |

## Further reading

**Apple**
- [ScreenCaptureKit](https://developer.apple.com/documentation/screencapturekit)
- [VideoToolbox](https://developer.apple.com/documentation/videotoolbox)
- WWDC21 "Explore low-latency video encoding with VideoToolbox"
- [Network.framework](https://developer.apple.com/documentation/network)
- [Core Audio](https://developer.apple.com/documentation/coreaudio)

**Android and the Quest**
- [MediaCodec](https://developer.android.com/reference/android/media/MediaCodec): read "Data Processing"
  and "Adaptive Playback"
- [AudioTrack](https://developer.android.com/reference/android/media/AudioTrack)
- [adb](https://developer.android.com/tools/adb)
- [Meta Horizon OS developer docs](https://developers.meta.com/horizon/documentation/): Android apps, and
  the OpenXR native SDK

**OpenXR**
- [The OpenXR specification](https://registry.khronos.org/OpenXR/specs/1.1/html/xrspec.html): the
  extensions used here are `XR_KHR_android_surface_swapchain`, `XR_KHR_composition_layer_cylinder`,
  `XR_FB_passthrough`, `XR_FB_composition_layer_image_layout`, `XR_FB_composition_layer_settings` and
  `XR_FB_display_refresh_rate`
- [OpenXR-SDK-Source](https://github.com/KhronosGroup/OpenXR-SDK-Source): the loader, and a sample app

**Video**
- An overview of H.264/HEVC frame types and NAL units (search "HEVC NAL unit types")
- [ffmpeg](https://ffmpeg.org/ffmpeg-filters.html): the `ssim` and `psnr` filters

**Similar projects to learn from**
- [scrcpy](https://github.com/Genymobile/scrcpy): streams an Android screen to a computer over adb, the
  mirror image of this project
- [ALVR](https://github.com/alvr-org/ALVR): streams PC VR to Quest headsets
- [DeskPad](https://github.com/Stengo/DeskPad): a virtual display on macOS

[← Back to the guide's contents](README.md)
