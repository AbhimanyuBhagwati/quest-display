#!/usr/bin/env python3
"""A pretend Quest, for testing (and learning) the Mac side without a headset.

It speaks the same protocol as the Quest app (docs/PROTOCOL.md): it asks for a display stream (or the sound),
reads what the Mac sends, acknowledges every frame so the Mac can measure latency, and can save the video
so you can check it with ffmpeg.

    mac/.build/release/quest-display --port 28299 --test-pattern    # in one terminal
    tools/fake_quest.py --port 28299 --save stream.hevc              # in another
    ffprobe stream.hevc                                              # it's a normal HEVC stream

Options: --display ID (0 = main), --seconds N, --save FILE, --audio (ask for the sound instead).
"""
import argparse
import math
import socket
import struct
import time

PROTOCOL_VERSION = 3
HELLO, ACK = 0x80, 0x81
CONFIG, FRAME, STREAM_END, AUDIO_FORMAT, AUDIO, STREAM_INFO = 0x01, 0x02, 0x04, 0x06, 0x07, 0x08
KIND_DISPLAY, KIND_AUDIO = 2, 3


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=28200)
    parser.add_argument("--display", type=int, default=0, help="Mac display ID; 0 = main display")
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--save", help="write the received video (Annex-B HEVC/H.264) to this file")
    parser.add_argument("--audio", action="store_true", help="ask for the Mac's sound instead of a display")
    args = parser.parse_args()

    sock = socket.create_connection(("127.0.0.1", args.port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(3)  # a still screen sends nothing; 3 s of total silence means something's wrong

    def send(message_type, payload=b""):
        # Every message: type u8, payload length u32, payload. Big-endian.
        sock.sendall(struct.pack(">BI", message_type, len(payload)) + payload)

    def read_exactly(count):
        data = b""
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                raise SystemExit("The Mac closed the connection.")
            data += chunk
        return data

    kind = KIND_AUDIO if args.audio else KIND_DISPLAY
    # HELLO: version u8, kind u8, target u32, two reserved u32s.
    send(HELLO, struct.pack(">BBIII", PROTOCOL_VERSION, kind, args.display, 0, 0))

    video = open(args.save, "wb") if args.save else None
    start = time.time()
    frames, video_bytes, audio_chunks, loudest = 0, 0, 0, 0.0
    size = None
    while time.time() - start < args.seconds:
        try:
            message_type, length = struct.unpack(">BI", read_exactly(5))
            body = read_exactly(length)
        except socket.timeout:
            print(f"{time.time() - start:5.2f}s  nothing received for 3 s — is the Mac side still sending?")
            break
        elapsed = time.time() - start

        if message_type == STREAM_INFO:
            print(f"{elapsed:5.2f}s  stream info: up to {struct.unpack('>II', body)}")
        elif message_type == CONFIG:
            codec, width, height = struct.unpack(">BII", body[:9])
            if (width, height) != size:
                print(f"{elapsed:5.2f}s  {'HEVC' if codec == 2 else 'H.264'} {width}×{height}")
                size = (width, height)
            if video:
                video.write(body[9:])  # the parameter sets, already in Annex-B form
        elif message_type == FRAME:
            pts, flags = struct.unpack(">QB", body[:9])
            frames += 1
            video_bytes += len(body) - 9
            if video:
                video.write(body[9:])
            # Echo the timestamp back, like the Quest does once a frame is on screen: that is how the Mac
            # measures latency. We claim 2 ms of "Quest time".
            send(ACK, struct.pack(">QI", pts, 2000))
        elif message_type == AUDIO_FORMAT:
            rate, channels = struct.unpack(">IB", body)
            print(f"{elapsed:5.2f}s  sound: {rate} Hz, {channels} channels")
        elif message_type == AUDIO:
            audio_chunks += 1
            samples = struct.unpack(f"<{(len(body) - 8) // 2}h", body[8:])
            loudest = max(loudest, math.sqrt(sum(s * s for s in samples) / max(len(samples), 1)) / 32768)
        elif message_type == STREAM_END:
            print(f"{elapsed:5.2f}s  stream ended: {body[2:].decode()}")
            break

    seconds = time.time() - start
    if frames:
        print(f"{frames} frames in {seconds:.1f} s ({frames / seconds:.0f} fps), "
              f"{video_bytes * 8 / seconds / 1e6:.1f} Mbit/s")
    if audio_chunks:
        print(f"{audio_chunks} sound chunks ({audio_chunks / seconds:.0f}/s), loudest RMS {loudest:.3f}")
    if video:
        video.close()
        print(f"saved {args.save}: check it with  ffprobe {args.save}")


if __name__ == "__main__":
    main()
