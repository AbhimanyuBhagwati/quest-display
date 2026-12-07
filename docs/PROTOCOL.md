# Wire protocol (version 3)

The Mac listens on `127.0.0.1:28200`. `adb reverse tcp:28200 tcp:28200` makes that port reachable from the
Quest's own `127.0.0.1` over the USB cable. Each Quest window opens its own connection:

- the **picker** opens one connection that lists displays, and adds or removes virtual desktops;
- **each display stream** (a Mac screen or a virtual desktop) gets its own connection, capture and video
  encoder.

Every message is:

```
[type: u8][payload length: u32][payload]
```

All integers are big-endian. `string16` is a UTF-8 string prefixed with its byte length as `u16`.

## Quest → Mac

| Type | Name | Payload |
|---|---|---|
| `0x80` | HELLO | version `u8` (= 3), kind `u8`, target `u32`, profile `u32`, reserved `u32` (send 0) — always the first message |
| `0x81` | ACK | pts `u64` (echoed from FRAME), quest time `u32` (µs from the frame being fully received to it being sent to the display) |
| `0x83` | LIST_DISPLAYS | *(empty)* — the picker wants a fresh display list |
| `0x84` | ADD_DESKTOP | *(empty)* — create a new virtual desktop |
| `0x85` | REMOVE_DESKTOP | display id `u32` — remove that virtual desktop |

HELLO's kind is one of:

- **0 = picker:** no stream.
- **2 = display:** target is the Mac display ID, or 0 for the main display.
- **3 = audio:** the Mac's sound; target is ignored. The newest audio connection gets it.

HELLO's profile says how a display stream is encoded (ignored for other kinds):

- **0 = standard:** the Mac's `--quality` setting (by default, native resolution when still and 2560 wide
  in motion).
- **1 = movie:** one size, at most 2560 wide, on the encoder's fast setting, so every frame arrives (up
  to the capture rate, 120 fps by default).
- **2 = coding:** native resolution when still, with three refinement passes; 2880 wide in motion.

To change profile, the Quest reconnects with a new HELLO.

## Mac → Quest

| Type | Name | Payload |
|---|---|---|
| `0x01` | CONFIG | codec `u8` (1 = H.264, 2 = HEVC), width `u32`, height `u32`, then the parameter sets (VPS/SPS/PPS) in Annex-B form |
| `0x02` | FRAME | pts `u64` (µs, Mac host clock), flags `u8` (bit 0 = key frame), then one access unit in Annex-B form |
| `0x03` | DISPLAY_LIST | error `string16` (empty if OK), count `u16`, then for each display: id `u32`, stream width `u32`, stream height `u32`, name `string16`, flags `u8` (bit 0 = main display, bit 1 = virtual desktop) |
| `0x04` | STREAM_END | reason `string16`. The stream is over (for example, its desktop was removed), and the Quest stops reconnecting. |
| `0x05` | DESKTOP_ADDED | display id `u32`, name `string16` — the desktop just created for this picker. The picker opens it. |
| `0x06` | AUDIO_FORMAT | sample rate `u32`, channels `u8`: sent once, before the first AUDIO |
| `0x07` | AUDIO | pts `u64` (µs, Mac host clock), then about 20 ms of interleaved little-endian 16-bit PCM |
| `0x08` | STREAM_INFO | max width `u32`, max height `u32`: sent before a stream's first frame. The stream changes size (full resolution when still, smaller in motion), and the decoder is set up for the largest. |

## Behavior

- **Fixed size.** A stream is the display scaled down to `--max-width` (default 1600), set when it starts.
  Resizing the Quest window scales the picture on the Quest; nothing is re-encoded. A Retina desktop is
  captured from twice its point size, which keeps small text smooth.
- **Adding a desktop.** ADD_DESKTOP replies once the new desktop is online (up to 3 seconds), with
  DESKTOP_ADDED and then a fresh DISPLAY_LIST. Desktops line up to the right of the main display, in
  number order.
- **Sound.** While an audio connection is open, the Mac mutes its default output device, and restores it
  on disconnect or quit. If more than 6 chunks are still unsent, the Mac drops new ones, and the Quest
  skips chunks once it's more than 80 ms behind.
- **Key frames.** A CONFIG message comes right before every key frame. The Quest only restarts its
  decoder when the CONFIG message has changed.
- **Backlog.** If a connection backs up (more than 3 frames queued), the Mac skips frames and resumes
  with a fresh key frame, so video never piles up and adds latency.
- **Latency.** The Mac subtracts the echoed pts in each ACK from its own clock to get end-to-end latency
  on one clock (capture, encode, USB, decode and display), so no clock sync is needed.
