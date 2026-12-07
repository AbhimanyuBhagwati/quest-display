import Foundation
import Network
import ScreenCaptureKit

/// One connection from the Quest: either the picker (lists, adds and removes desktops), or one display stream.
///
/// A stream has a fixed size, set when it starts: the display scaled down to fit `--max-width`. Resizing the
/// Quest window just scales the picture there; nothing is re-encoded.
final class ClientSession: @unchecked Sendable {  // state is confined to `queue`
    private let connection: NWConnection
    private let options: Options
    private let onClose: (ClientSession) -> Void
    private let queue = DispatchQueue(label: "session", qos: .userInteractive)

    // Accessed only on `queue`.
    private var kind: StreamKind?
    private var label = ""
    private var source: FrameSource?
    private var encoder: AdaptiveEncoder?
    private var stats: StreamStats?
    private var framesInFlight = 0
    private var waitingForKeyFrame = true
    private var closed = false

    /// Frames handed to the socket but not yet written out. Queueing more than this only adds latency,
    /// so past it we skip ahead to a fresh key frame instead.
    private let maxFramesInFlight = 3

    init(connection: NWConnection, options: Options, onClose: @escaping (ClientSession) -> Void) {
        self.connection = connection
        self.options = options
        self.onClose = onClose
    }

    func start() {
        connection.stateUpdateHandler = { [weak self] state in
            switch state {
            case .ready: self?.receive()
            case .failed, .cancelled: self?.close()
            default: break
            }
        }
        connection.start(queue: queue)
    }

    // MARK: - Messages from the Quest

    private func receive() {
        connection.receive(minimumIncompleteLength: 5, maximumLength: 5) { [weak self] header, _, _, error in
            guard let self, let header, header.count == 5, error == nil else {
                self?.connection.cancel()
                return
            }
            let type = header[header.startIndex]
            let length = Int(header.readBE(UInt32.self, at: 1))
            guard length > 0 else {
                self.handle(type, Data())
                self.receive()
                return
            }
            self.connection.receive(minimumIncompleteLength: length, maximumLength: length) { body, _, _, error in
                guard let body, body.count == length, error == nil else {
                    self.connection.cancel()
                    return
                }
                self.handle(type, body)
                self.receive()
            }
        }
    }

    private func handle(_ type: UInt8, _ body: Data) {
        switch MessageType(rawValue: type) {
        case .hello where body.count >= 14 && kind == nil:
            guard body[body.startIndex] == protocolVersion,
                  let kind = StreamKind(rawValue: body[body.startIndex + 1])
            else { return end("The Quest app and the Mac app are different versions. Run scripts/run.sh again.") }
            self.kind = kind
            if kind == .control {
                log("Quest picker connected")
            } else if kind == .audio {
                Task { await self.startAudio() }
            } else {
                let target = body.readBE(UInt32.self, at: 2)
                let profile = StreamProfile(rawValue: body.readBE(UInt32.self, at: 6)) ?? .standard
                Task { await self.startStream(displayID: target == 0 ? CGMainDisplayID() : target, profile: profile) }
            }

        case .listDisplays where kind == .control:
            sendDisplayList()

        case .addDesktop where kind == .control:
            guard let id = Desktops.shared.add() else {
                log("macOS wouldn't create another desktop")
                return sendDisplayList(error: "macOS wouldn't create another desktop.")
            }
            Task {
                let online = await Desktops.shared.activate(id)
                self.queue.async {
                    guard online, let name = Desktops.shared.displays().first(where: { $0.id == id })?.name else {
                        Desktops.shared.remove(id)
                        return self.sendDisplayList(error: "The new desktop didn't come online. Try again.")
                    }
                    log("Added \(name) (move the cursor off the right edge of your main display to reach it)")
                    var payload = Data()
                    payload.appendBE(UInt32(id))
                    payload.appendString16(name)
                    self.connection.send(content: message(.desktopAdded, payload), completion: .idempotent)
                    self.sendDisplayList()
                }
            }

        case .removeDesktop where kind == .control && body.count >= 4:
            let id = body.readBE(UInt32.self, at: 0)
            let name = Desktops.shared.displays().first { $0.id == id }?.name ?? "desktop"
            if Desktops.shared.remove(id) { log("Removed \(name); its windows moved back to your other screens") }
            sendDisplayList()

        case .ack where body.count >= 12:
            let ptsUs = body.readBE(UInt64.self, at: 0)
            let questUs = UInt64(body.readBE(UInt32.self, at: 8))
            let now = HostClock.nowMicros()
            if now > ptsUs { stats?.acknowledged(totalUs: now - ptsUs, questUs: questUs) }

        default:
            break
        }
    }

    // MARK: - Picker

    private func sendDisplayList(error: String = "") {
        var payload = Data()
        let displays = Desktops.shared.displays()
        payload.appendString16(error)
        payload.appendBE(UInt16(displays.count))
        for display in displays {
            let size = streamSize(display)
            payload.appendBE(UInt32(display.id))
            payload.appendBE(UInt32(size.width))
            payload.appendBE(UInt32(size.height))
            payload.appendString16(display.name)
            payload.append((display.isMain ? DisplayFlags.main : 0) | (display.isDesktop ? DisplayFlags.desktop : 0))
        }
        connection.send(content: message(.displayList, payload), completion: .idempotent)
    }

    // MARK: - Streaming

    /// The display's pixels scaled down to `--max-width`. A Retina desktop is captured at twice its point size
    /// and scaled down, which keeps small text smooth.
    private func streamSize(_ display: DisplayInfo) -> (width: Int, height: Int) {
        fitSize(width: display.pixelWidth, height: display.pixelHeight, maxWidth: options.maxWidth, maxHeight: 8192)
    }

    private func startStream(displayID: CGDirectDisplayID, profile: StreamProfile) async {
        do {
            guard let info = Desktops.shared.displays().first(where: { $0.id == displayID }) else {
                return end("That desktop isn't there anymore. Pick another one in Quest Display.")
            }
            // Movie: one fixed size, fast encoder — no switching sizes, no frames lost to a slow full-size encode.
            // Coding: a little sharper in motion (2880 still encodes at ~67+ fps), one more refinement pass when still.
            let fixedWidth = profile == .movie ? min(options.maxWidth, Self.movieWidth) : options.maxWidth
            let size = fitSize(width: info.pixelWidth, height: info.pixelHeight, maxWidth: fixedWidth, maxHeight: 8192)
            let motionWidth = switch profile {
            case .standard: options.motionWidth
            case .movie: 0
            case .coding: options.motionWidth > 0 ? max(options.motionWidth, Self.codingMotionWidth) : 0
            }
            let motion = motionWidth > 0 && motionWidth < size.width
                ? fitSize(width: info.pixelWidth, height: info.pixelHeight, maxWidth: motionWidth, maxHeight: 8192)
                : nil
            let source: FrameSource
            if options.testPattern && info.isMain {
                source = TestPattern(width: size.width, height: size.height)
            } else {
                guard let display = try await shareableDisplay(displayID) else {
                    return end("macOS didn't make \(info.name) available for capture.")
                }
                source = ScreenCapturer(
                    filter: SCContentFilter(display: display, excludingWindows: []), width: size.width, height: size.height)
            }
            // Bitrate scales with the picture and the frame rate (for video and motion; still text needs little),
            // up to the Quest decoder's rated 160 Mbps. 2560 wide at 120 fps gets all of it.
            let bitrate = options.bitrateMbps * Double(options.fps) / 60
            let maxBitrate = options.maxBitrateMbps
            let encoder = try AdaptiveEncoder(
                codec: options.codec, stillSize: size, motionSize: motion, fps: options.fps,
                fastStill: profile == .movie, refinePasses: profile == .coding ? 3 : 2,
                bitrateMbps: { min(max(bitrate * Double($0.width * $0.height) / Double(1600 * 1000), 8), maxBitrate) })

            let installed = queue.sync { install(source: source, encoder: encoder, label: info.name, profile: profile) }
            if installed { try await source.start(fps: options.fps) }
        } catch let error as SCStreamError where error.code == .userDeclined {
            end("Screen Recording permission is needed on the Mac (System Settings → Privacy & Security → Screen & System Audio Recording).")
        } catch {
            end("Couldn't start streaming: \(error.localizedDescription)")
        }
    }

    private static let movieWidth = 2560
    private static let codingMotionWidth = 2880

    private func install(source: FrameSource, encoder: AdaptiveEncoder, label: String, profile: StreamProfile) -> Bool {
        guard !closed else { return false }
        self.source = source
        self.encoder = encoder
        self.label = label
        let stats = StreamStats(label: label)
        self.stats = stats
        StatusBoard.shared.add(stats)

        source.onFrame = { [weak encoder] pixelBuffer, ptsUs in encoder?.frameCaptured(pixelBuffer, ptsUs: ptsUs) }
        source.onStop = { [weak self] in self?.end("\(label) was removed.") }
        encoder.onEncoded = { [weak self] frame, width, height in
            stats.encoded(macUs: frame.readyUs > frame.ptsUs ? frame.readyUs - frame.ptsUs : 0)
            self?.send(frame, width: width, height: height)
        }
        var info = Data()
        info.appendBE(UInt32(encoder.stillSize.width))
        info.appendBE(UInt32(encoder.stillSize.height))
        connection.send(content: message(.streamInfo, info), completion: .idempotent)
        encoder.requestKeyFrame()
        let still = "\(encoder.stillSize.width)×\(encoder.stillSize.height)"
        let mode = profile == .standard ? "" : " (\(profile.name))"
        if let motion = encoder.motionSize {
            log("Streaming \(label)\(mode) at \(still) when still, \(motion.width)×\(motion.height) in motion")
        } else {
            log("Streaming \(label)\(mode) at \(still), up to \(options.fps) fps")
        }
        return true
    }

    private func send(_ frame: EncodedFrame, width: Int, height: Int) {
        queue.async { [self] in
            guard !closed, connection.state == .ready else { return }
            if !frame.isKeyFrame {
                // Frames after a gap would reference missing pictures; wait for the next key frame.
                if waitingForKeyFrame { return }
                if framesInFlight >= maxFramesInFlight {
                    waitingForKeyFrame = true
                    stats?.frameDropped()
                    encoder?.requestKeyFrame()
                    return
                }
            }
            waitingForKeyFrame = false

            var packet = Data(capacity: frame.data.count + 64)
            if frame.isKeyFrame, let parameterSets = frame.parameterSets {
                var config = Data()
                config.append(options.codec.rawValue)
                config.appendBE(UInt32(width))
                config.appendBE(UInt32(height))
                config.append(parameterSets)
                packet.append(message(.config, config))
            }
            var payload = Data(capacity: frame.data.count + 9)
            payload.appendBE(frame.ptsUs)
            payload.append(frame.isKeyFrame ? FrameFlags.keyFrame : 0)
            payload.append(frame.data)
            packet.append(message(.frame, payload))

            framesInFlight += 1
            let size = packet.count
            let stats = self.stats
            connection.send(content: packet, completion: .contentProcessed { [weak self] _ in
                self?.framesInFlight -= 1
                stats?.frameSent(bytes: size)
            })
        }
    }

    // MARK: - Audio

    private var audioInFlight = 0

    private func startAudio() async {
        guard options.audio else { return end("Sound stays on the Mac (quest-display was started with --no-audio).") }
        let error = await AudioHub.shared.attach(self, muteMac: !options.macSpeakers) { [weak self] pcm, ptsUs in
            self?.sendAudio(pcm, ptsUs: ptsUs)
        }
        if let error {
            let declined = (error as? SCStreamError)?.code == .userDeclined
            return end(declined
                ? "Screen & System Audio Recording permission is needed on the Mac for sound."
                : "Couldn't capture the Mac's sound: \(error.localizedDescription)")
        }
        queue.async { [self] in
            guard !closed else { return AudioHub.shared.detach(self) }
            label = "Audio"
            var format = Data()
            format.appendBE(UInt32(SystemAudio.sampleRate))
            format.append(UInt8(SystemAudio.channels))
            connection.send(content: message(.audioFormat, format), completion: .idempotent)
            log(options.macSpeakers
                ? "Playing the Mac's sound on the Quest (and the Mac)"
                : "Playing the Mac's sound on the Quest; the Mac's speakers are muted until it stops")
        }
    }

    private func sendAudio(_ pcm: Data, ptsUs: UInt64) {
        queue.async { [self] in
            guard !closed, connection.state == .ready else { return }
            // Backed up: drop 20 ms of sound rather than fall behind the picture.
            guard audioInFlight < 6 else { return }
            var payload = Data(capacity: pcm.count + 8)
            payload.appendBE(ptsUs)
            payload.append(pcm)
            audioInFlight += 1
            connection.send(content: message(.audio, payload), completion: .contentProcessed { [weak self] _ in
                self?.audioInFlight -= 1
            })
        }
    }

    // MARK: - Ending

    /// Tells the Quest why the stream is over, then closes.
    private func end(_ reason: String) {
        queue.async { [self] in
            guard !closed else { return }
            log("\(label.isEmpty ? "Stream" : label): \(reason)")
            var payload = Data()
            payload.appendString16(reason)
            connection.send(content: message(.streamEnd, payload), completion: .contentProcessed { [weak self] _ in
                self?.close()
            })
        }
    }

    private func close() {
        guard !closed else { return }
        closed = true
        encoder?.stop()
        source?.stop()
        source = nil
        encoder = nil
        if let stats {
            StatusBoard.shared.remove(stats)
            log("Stopped streaming \(label)")
        }
        if kind == .audio {
            AudioHub.shared.detach(self)
            log("Sound is back on the Mac")
        }
        connection.cancel()
        onClose(self)
    }
}
