# 4. A tiny protocol over a USB tunnel

**Goal:** get the compressed frames from the Mac to the Quest over the cable, and measure how long the
whole trip takes.

Files: [`Protocol.swift`](../../mac/Sources/QuestDisplay/Protocol.swift),
[`Server.swift`](../../mac/Sources/QuestDisplay/Server.swift),
[`Session.swift`](../../mac/Sources/QuestDisplay/Session.swift), and on the Quest
[`Protocol.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/Protocol.kt). The full format is in
[docs/PROTOCOL.md](../PROTOCOL.md).

## The transport: TCP through adb

How do bytes get from a Mac program to a Quest app over USB? Writing a raw USB driver is hard. But adb
already runs a reliable channel over the cable, and it can **forward TCP ports** through it:

```bash
adb reverse tcp:28200 tcp:28200
```

After this, **when an app on the Quest connects to its own `127.0.0.1:28200`, adb carries the
connection over USB to the Mac's `127.0.0.1:28200`.** So both programs just use ordinary TCP sockets, and
neither knows USB is involved. (`adb forward` does the opposite direction.)

Why TCP, not UDP (which many streaming apps use)? A USB cable doesn't drop packets the way Wi-Fi does,
so TCP's reliability costs almost nothing here, and it keeps things simple: nothing is lost or arrives
out of order. We only have to stop TCP from **batching** small writes: `TCP_NODELAY` / `tcpNoDelay =
true` on both sides.

## A protocol in one line

TCP is a stream of bytes with no built-in "messages". So we frame every message the same way:

```
[type: 1 byte][payload length: 4 bytes][payload]      all numbers big-endian
```

The reader reads 5 bytes, learns how long the payload is, and reads exactly that much. Here's writing a
message on the Mac:

```swift
func message(_ type: MessageType, _ payload: Data = Data()) -> Data {
    var data = Data(capacity: payload.count + 5)
    data.append(type.rawValue)
    data.appendBE(UInt32(payload.count))     // big-endian ("network byte order")
    data.append(payload)
    return data
}
```

And reading one on the Quest, where Java's `DataInputStream` is big-endian already:

```kotlin
val type = input.readUnsignedByte()
val length = input.readInt()
when (type) {
    MSG_FRAME -> { val ptsUs = input.readLong(); val flags = input.readUnsignedByte(); /* …then length - 9 bytes of video */ }
    // …
    else -> input.readFully(ByteArray(length))   // unknown message: skip it. Newer Macs can add messages safely.
}
```

That last line matters. **Skipping unknown messages** is what let us add STREAM_INFO later without
breaking older apps.

### The messages

| Direction | Message | Carries |
|---|---|---|
| Quest → Mac | HELLO | protocol version, *kind* (picker, display or audio), which display |
| Mac → Quest | CONFIG | codec, width, height, parameter sets (VPS/SPS/PPS) |
| Mac → Quest | FRAME | timestamp, key-frame flag, one compressed frame |
| Quest → Mac | ACK | the frame's timestamp, echoed back once it's on screen |

There are a few more for the picker, sound and quality, covered in later chapters.

**One connection per purpose.** Each Quest window, the picker, and the sound each open their own
connection and say what they want in HELLO. The Mac gives each connection its own `ClientSession`, with
its own capture and encoder (Chapter 7). This is much simpler than multiplexing everything over one
socket.

## The server (Mac)

Apple's **Network.framework** makes the listening side short ([`Server.swift`](../../mac/Sources/QuestDisplay/Server.swift)):

```swift
let tcp = NWProtocolTCP.Options()
tcp.noDelay = true
let parameters = NWParameters(tls: nil, tcp: tcp)
// Loopback only: the screen is never exposed to the network, only to adb's USB tunnel.
parameters.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: 28200)!)
let listener = try NWListener(using: parameters)
listener.newConnectionHandler = { connection in /* create a ClientSession for it */ }
listener.start(queue: queue)
```

**Binding to `127.0.0.1` is a privacy feature.** Nobody else on your Wi-Fi can connect and watch your
screen. Only adb's tunnel can reach it.

### Don't let video pile up (backpressure)

If the Quest ever falls behind, frames would queue in the socket and every later frame would arrive late
too. So the session counts frames handed to the socket but not yet written. Past 3, it **skips** frames
until the next key frame. The picture freezes for a moment rather than falling behind for good.

```swift
if framesInFlight >= maxFramesInFlight {     // 3
    waitingForKeyFrame = true                 // drop P-frames: they'd reference a missing picture
    encoder?.requestKeyFrame()
    return
}
```

## Measuring latency with one clock

To measure latency you normally need two synchronised clocks. We avoid that with an echo:

1. The Mac stamps each frame with **when it was on the Mac's screen** (Chapter 3's `displayTime`), in
   the Mac's clock.
2. The Quest decodes and shows the frame, then **sends the same stamp back** (ACK).
3. The Mac subtracts: **now − stamp = the full trip.** Capture, encode, USB, decode and display, all
   measured on one clock.

The ACK also carries how long the frame spent on the Quest, and the Mac knows its own encode time. So it
can split the total:

```
 60 fps ·  14.1 Mbps · latency 17.1 ms (p95 19.8) = Mac 11.2 + USB 1.9 + Quest 4.0
```

(The "USB" part is everything left over: the tunnel plus any queueing, plus the ACK's short trip back.)

## ✅ Checkpoint: a fake Quest

[`tools/fake_quest.py`](../../tools/fake_quest.py) speaks the protocol from Python: it sends HELLO, reads
CONFIG and FRAME messages, ACKs every frame, and saves the video. With the test pattern from Chapter 3
running:

```bash
mac/.build/release/quest-display --test-pattern --port 28299        # terminal 1
tools/fake_quest.py --port 28299 --seconds 5 --save test.hevc         # terminal 2
ffprobe test.hevc                        # → hevc, 2560x1662 …: a normal video stream
ffmpeg -v error -i test.hevc -f null -   # no output = every frame decoded cleanly
```

Terminal 1 shows the latency line, now fed by the fake Quest's ACKs. **Read `fake_quest.py` from top to
bottom.** It's under 150 lines, and it's the whole protocol from the Quest's side.

## Exercises

1. Run two fake Quests at once. The Mac gives each its own session and encoder. What does the status line
   show?
2. Make the fake Quest wait 100 ms before each ACK. Which part of the latency breakdown grows? (Hint:
   the "USB" part is what's left over.)

Next: [5. The Quest app: receive and decode →](05-quest-receiver.md)
