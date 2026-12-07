import CoreGraphics
import Foundation
import ScreenCaptureKit

struct Options {
    var port: UInt16 = 28200
    var fps = 120  // ProMotion and the theater both run at 120 Hz; the encoder skips frames it can't keep up with
    var bitrateMbps = 30.0
    var maxBitrateMbps = 160.0  // the Quest 3 decoder's rated maximum
    var maxWidth = 3840  // --quality sharp: the display's own pixels when still (a Retina desktop is 3200×2000)
    var motionWidth = 2560  // --quality sharp: this wide while the picture moves, to keep the frame rate up
    var codec = VideoCodec.hevc
    var listDisplays = false
    var testPattern = false
    var desktops = 0
    var desktopWidth = 1600
    var desktopHeight = 1000
    var hiDPI = true
    var audio = true
    var macSpeakers = false

    static let usage = """
    Usage: quest-display [options]

    Streams your Mac's displays to the Quest Display app over USB (via adb reverse), and adds virtual
    desktops: extra monitors that only exist in the headset. Pick and add them from the picker in the
    headset; each opens in its own Quest window, which you can move and resize (the picture scales).

      --desktops N          Add N virtual desktops at start (more can be added from the headset)
      --desktop-size WxH    Desktop size in points (default 1600x1000)
      --no-hidpi            Render desktops at 1x instead of Retina (less sharp, less work)
      --list-displays       List displays (with any --desktops added) and exit
      --quality Q           sharp: the display's own pixels when still, 2560 wide in motion (default)
                            native: always the display's own pixels (~35 fps in motion)
                            balanced: always 2560 wide · light: always 1600 wide (least work and heat)
      --max-width PX        Stream width limit, instead of --quality
      --fps N               Max frame rate (default 120)
      --bitrate MBPS        Bitrate for a 1600×1000 stream at 60 fps in Mbps; others scale with their size
                            and frame rate, up to 160 (default 30)
      --codec hevc|h264     Video codec (default hevc)
      --port N              TCP port (default 28200)
      --test-pattern        "Main display" shows a moving test pattern instead
      --mac-speakers        Play sound on the Mac's speakers too (by default they're muted while the
                            Quest plays it, and restored afterwards)
      --no-audio            Keep the sound on the Mac only
    """

    static func parse(_ arguments: [String]) -> Options {
        var options = Options()
        var iterator = arguments.makeIterator()
        func value(for flag: String) -> String {
            guard let value = iterator.next() else { fail("\(flag) needs a value") }
            return value
        }
        func number<T: LosslessStringConvertible>(for flag: String) -> T {
            guard let number = T(value(for: flag)) else { fail("\(flag) must be a number") }
            return number
        }
        while let argument = iterator.next() {
            switch argument {
            case "--port": options.port = number(for: argument)
            case "--fps": options.fps = number(for: argument)
            case "--bitrate": options.bitrateMbps = number(for: argument)
            case "--max-width": options.maxWidth = number(for: argument)
            case "--quality":
                switch value(for: argument).lowercased() {
                case "sharp", "high": (options.maxWidth, options.motionWidth) = (3840, 2560)
                case "native", "max": (options.maxWidth, options.motionWidth) = (3840, 0)
                case "balanced", "medium": (options.maxWidth, options.motionWidth) = (2560, 0)
                case "light", "low": (options.maxWidth, options.motionWidth) = (1600, 0)
                default: fail("--quality must be sharp, native, balanced or light")
                }
            case "--codec":
                switch value(for: argument).lowercased() {
                case "hevc", "h265": options.codec = .hevc
                case "h264", "avc": options.codec = .h264
                default: fail("--codec must be hevc or h264")
                }
            case "--list-displays": options.listDisplays = true
            case "--desktops": options.desktops = number(for: argument)
            case "--desktop-size":
                let parts = value(for: argument).lowercased().split(separator: "x").compactMap { Int($0) }
                guard parts.count == 2, parts[0] >= 640, parts[1] >= 480 else { fail("--desktop-size must look like 1600x1000") }
                options.desktopWidth = parts[0]
                options.desktopHeight = parts[1]
            case "--no-hidpi": options.hiDPI = false
            case "--test-pattern": options.testPattern = true
            case "--mac-speakers": options.macSpeakers = true
            case "--no-audio": options.audio = false
            case "-h", "--help":
                print(usage)
                exit(0)
            default: fail("Unknown option \(argument)\n\n\(usage)")
            }
        }
        return options
    }
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data("quest-display: \(message)\n".utf8))
    exit(2)
}

final class App {
    private let options: Options
    private var server: Server?

    init(options: Options) {
        self.options = options
    }

    func run() async throws {
        let desktops = Desktops.shared
        desktops.width = options.desktopWidth
        desktops.height = options.desktopHeight
        desktops.hiDPI = options.hiDPI
        if options.desktops > 0 && !desktops.isSupported {
            fail("This version of macOS doesn't offer virtual displays (CGVirtualDisplay), so desktops can't be added.")
        }
        for _ in 0..<options.desktops {
            guard let id = desktops.add() else { fail("macOS wouldn't create a virtual desktop.") }
            await desktops.activate(id)
        }

        if options.listDisplays {
            for display in desktops.displays() {
                print("\(display.id)\t\(display.name)\t\(display.pointWidth)×\(display.pointHeight) points, \(display.pixelWidth)×\(display.pixelHeight) pixels")
            }
            desktops.removeAll()
            exit(0)
        }
        if !options.testPattern {
            // Ask for Screen Recording permission now rather than when the headset first asks.
            _ = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        }

        let server = try Server(options: options)
        server.start()
        self.server = server

        print("""
        Quest Display — ready. In the headset, open Quest Display: pick a display, or add a desktop.
        Desktops sit to the right of your main display: move the cursor off its right edge to reach them.
        \(options.codec.name), up to \(options.fps) fps. Listening on 127.0.0.1:\(options.port) (over USB via adb reverse). \
        Ctrl-C to stop (desktops are removed; their windows move back).

        """)
        StatusBoard.shared.start()
    }
}

setvbuf(stdout, nil, _IONBF, 0)
// Connect to the window server on the main thread. Command-line tools don't do this by themselves, and
// display lookups from background threads assert without it ("CGS_REQUIRE_INIT").
_ = CGMainDisplayID()
// Ctrl-C / quit: remove our desktops first, so their windows move straight back to the Mac's own screens.
var quitSignals: [DispatchSourceSignal] = []
for number in [SIGINT, SIGTERM, SIGHUP] {
    signal(number, SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
    source.setEventHandler {
        print("")
        MacSpeakers.shared.restore()  // first: nothing after this can leave the Mac muted
        Desktops.shared.removeAll()
        exit(0)
    }
    source.resume()
    quitSignals.append(source)
}

// However we exit, the Mac's speakers come back.
atexit { MacSpeakers.shared.restore() }

let app = App(options: Options.parse(Array(CommandLine.arguments.dropFirst())))
Task {
    do {
        try await app.run()
    } catch let error as SCStreamError where error.code == .userDeclined {
        fail("""
        Screen Recording permission is needed. Allow your terminal app in System Settings → \
        Privacy & Security → Screen & System Audio Recording, then restart the terminal. \
        (Or try --test-pattern.)
        """)
    } catch {
        fail("\(error)")
    }
}
dispatchMain()
