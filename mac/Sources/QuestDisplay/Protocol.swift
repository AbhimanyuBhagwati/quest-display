import Darwin
import Foundation

/// Wire format shared with the Quest app — see docs/PROTOCOL.md.
/// Every message is `[type: u8][payload length: u32][payload]`, big-endian.
enum MessageType: UInt8 {
    /// Mac → Quest: codec u8, width u32, height u32, Annex-B parameter sets.
    case config = 0x01
    /// Mac → Quest: pts µs u64, flags u8 (bit 0 = key frame), Annex-B access unit.
    case frame = 0x02
    /// Mac → Quest: error string16, count u16, then per display: id u32, stream width u32, stream height u32,
    /// name string16, flags u8 (see `DisplayFlags`).
    case displayList = 0x03
    /// Mac → Quest: reason string16. The stream is over (e.g. its desktop was removed).
    case streamEnd = 0x04
    /// Mac → Quest: id u32 and name string16 of the desktop just created for this picker.
    case desktopAdded = 0x05
    /// Mac → Quest (audio): sample rate u32, channels u8. Sent once before the sound.
    case audioFormat = 0x06
    /// Mac → Quest (audio): pts µs u64, then ~20 ms of interleaved little-endian Int16 PCM.
    case audio = 0x07
    /// Mac → Quest, before a stream's first frame: the largest width u32 and height u32 it will use. The stream
    /// changes size (full resolution when still, smaller in motion), so the decoder is set up for this size.
    case streamInfo = 0x08

    /// Quest → Mac, first message on every connection: version u8, kind u8, target u32, profile u32 (display
    /// streams; see `StreamProfile`), reserved u32.
    case hello = 0x80
    /// Quest → Mac: pts µs u64, time on the Quest from frame received to shown, µs u32.
    case ack = 0x81
    /// Quest → Mac (picker): send a fresh display list.
    case listDisplays = 0x83
    /// Quest → Mac (picker): create a new virtual desktop.
    case addDesktop = 0x84
    /// Quest → Mac (picker): remove the virtual desktop with this id u32.
    case removeDesktop = 0x85
}

let protocolVersion: UInt8 = 3

/// What a connection from the Quest is for.
enum StreamKind: UInt8 {
    /// The picker: lists, adds and removes desktops; streams nothing.
    case control = 0
    /// A display; target = its display ID, or 0 for the main display.
    case display = 2
    /// The Mac's sound, to play on the Quest's speakers.
    case audio = 3
}

/// How a display stream is encoded, chosen by the Quest for each connection (the theater's Movie and Coding modes).
enum StreamProfile: UInt32 {
    /// The `--quality` setting: the display's own pixels when still, 2560 wide in motion.
    case standard = 0
    /// Video: one size (2560 wide) on the encoder's fast setting, so every frame arrives (up to 120 fps).
    case movie = 1
    /// Text: the display's own pixels when still, plus an extra refinement pass; 2880 wide in motion.
    case coding = 2

    var name: String {
        switch self {
        case .standard: "standard"
        case .movie: "Movie mode"
        case .coding: "Coding mode"
        }
    }
}

enum DisplayFlags {
    static let main: UInt8 = 1
    /// One of our virtual desktops, which the picker can remove.
    static let desktop: UInt8 = 2
}

enum FrameFlags {
    static let keyFrame: UInt8 = 1
}

func message(_ type: MessageType, _ payload: Data = Data()) -> Data {
    var data = Data(capacity: payload.count + 5)
    data.append(type.rawValue)
    data.appendBE(UInt32(payload.count))
    data.append(payload)
    return data
}

extension Data {
    mutating func appendBE<T: FixedWidthInteger>(_ value: T) {
        Swift.withUnsafeBytes(of: value.bigEndian) { append(contentsOf: $0) }
    }

    /// A UTF-8 string prefixed with its byte length as u16.
    mutating func appendString16(_ string: String) {
        let bytes = Data(string.utf8.prefix(Int(UInt16.max)))
        appendBE(UInt16(bytes.count))
        append(bytes)
    }

    func readBE<T: FixedWidthInteger>(_: T.Type, at offset: Int) -> T {
        var value: T = 0
        for i in 0..<MemoryLayout<T>.size {
            value = value << 8 | T(self[startIndex + offset + i])
        }
        return value
    }
}

/// Microseconds on the Mac's monotonic host clock — the same clock ScreenCaptureKit stamps frames with,
/// so "now minus a frame's timestamp" is its age.
enum HostClock {
    private static let timebase: mach_timebase_info_data_t = {
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        return info
    }()

    static func micros(fromMachTicks ticks: UInt64) -> UInt64 {
        ticks * UInt64(timebase.numer) / UInt64(timebase.denom) / 1000
    }

    static func nowMicros() -> UInt64 {
        micros(fromMachTicks: mach_absolute_time())
    }
}
