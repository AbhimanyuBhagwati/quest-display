package dev.questdisplay.receiver

import java.io.DataInputStream
import java.nio.ByteBuffer

// Wire format shared with the Mac sender — see docs/PROTOCOL.md.
// Every message is [type: u8][payload length: u32][payload], big-endian.

const val PORT = 28200
const val PROTOCOL_VERSION = 3

/** Mac → Quest: codec u8, width u32, height u32, Annex-B parameter sets. */
const val MSG_CONFIG = 0x01

/** Mac → Quest: pts µs u64, flags u8, Annex-B access unit. */
const val MSG_FRAME = 0x02

/** Mac → Quest: error string16, count u16, then per display: id u32, width u32, height u32, name string16, flags u8. */
const val MSG_DISPLAY_LIST = 0x03

/** Mac → Quest: reason string16. The stream is over. */
const val MSG_STREAM_END = 0x04

/** Mac → Quest: id u32 and name string16 of the desktop just created for this picker. */
const val MSG_DESKTOP_ADDED = 0x05

/** Mac → Quest (audio): sample rate u32, channels u8. */
const val MSG_AUDIO_FORMAT = 0x06

/** Mac → Quest (audio): pts µs u64, then ~20 ms of interleaved little-endian 16-bit PCM. */
const val MSG_AUDIO = 0x07

/** Mac → Quest, before a stream's first frame: the largest width u32 and height u32 the stream will use. */
const val MSG_STREAM_INFO = 0x08

/** Quest → Mac, first on every connection: version u8, kind u8, target u32, panel width u32, panel height u32. */
const val MSG_HELLO = 0x80

/** Quest → Mac: pts µs u64, time on the Quest from frame received to shown, µs u32. */
const val MSG_ACK = 0x81

/** Quest → Mac (picker): send a fresh display list. */
const val MSG_LIST_DISPLAYS = 0x83

/** Quest → Mac (picker): create a new virtual desktop. */
const val MSG_ADD_DESKTOP = 0x84

/** Quest → Mac (picker): remove the desktop with this id u32. */
const val MSG_REMOVE_DESKTOP = 0x85

/** What a connection is for. */
const val KIND_CONTROL = 0
const val KIND_DISPLAY = 2
const val KIND_AUDIO = 3

/** How the Mac encodes a display stream (HELLO's profile). */
const val PROFILE_STANDARD = 0  // the Mac's --quality setting: full resolution when still, 2560 wide in motion
const val PROFILE_MOVIE = 1  // one size (2560 wide), fast encoder: every frame, up to 120 fps
const val PROFILE_CODING = 2  // full resolution when still, refined; 2880 wide in motion

/** Display list flags. */
const val DISPLAY_MAIN = 1
const val DISPLAY_DESKTOP = 2

const val CODEC_H264 = 1
const val CODEC_HEVC = 2

const val FLAG_KEY_FRAME = 1

fun message(type: Int, payloadSize: Int, fill: ByteBuffer.() -> Unit = {}): ByteArray {
    val buffer = ByteBuffer.allocate(5 + payloadSize)
    buffer.put(type.toByte()).putInt(payloadSize)
    buffer.fill()
    return buffer.array()
}

/** Version u8, kind u8, target u32, profile u32 (display streams), reserved u32. */
fun helloMessage(kind: Int, target: Int, profile: Int = PROFILE_STANDARD) = message(MSG_HELLO, 14) {
    put(PROTOCOL_VERSION.toByte()).put(kind.toByte()).putInt(target).putInt(profile).putInt(0)
}

fun DataInputStream.readString16(): String {
    val bytes = ByteArray(readUnsignedShort())
    readFully(bytes)
    return String(bytes, Charsets.UTF_8)
}
