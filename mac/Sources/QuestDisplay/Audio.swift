import CoreAudio
import CoreMedia
import Foundation
import ScreenCaptureKit

/// Captures everything the Mac plays (except this program) as 16-bit stereo PCM, in ~20 ms chunks.
///
/// ScreenCaptureKit taps the sound before the output device, so it keeps capturing while the Mac's speakers
/// are muted — which is what lets the Quest play it instead of the Mac.
final class SystemAudio: NSObject, SCStreamOutput, SCStreamDelegate {
    static let sampleRate = 48_000
    static let channels = 2

    /// PCM (interleaved little-endian Int16) and its host-clock time in µs.
    var onChunk: ((Data, UInt64) -> Void)?
    /// The capture stopped by itself (macOS can interrupt it).
    var onStop: (() -> Void)?

    private var stream: SCStream?
    private let queue = DispatchQueue(label: "audio", qos: .userInteractive)

    func start() async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first else { throw SCStreamError(.noDisplayList) }
        let config = SCStreamConfiguration()
        config.capturesAudio = true
        config.sampleRate = Self.sampleRate
        config.channelCount = Self.channels
        config.excludesCurrentProcessAudio = true
        // Audio only: ScreenCaptureKit needs a picture too, so ask for the smallest, slowest one and ignore it.
        config.width = 2
        config.height = 2
        config.minimumFrameInterval = CMTime(value: 1, timescale: 1)
        let stream = SCStream(filter: SCContentFilter(display: display, excludingWindows: []), configuration: config,
                              delegate: self)
        try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
        try await stream.startCapture()
        self.stream = stream
    }

    func stop() {
        onStop = nil
        stream?.stopCapture { _ in }
        stream = nil
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, let format = sampleBuffer.formatDescription?.audioStreamBasicDescription,
              format.mFormatFlags & kAudioFormatFlagIsFloat != 0
        else { return }
        let frames = sampleBuffer.numSamples
        let nonInterleaved = format.mFormatFlags & kAudioFormatFlagIsNonInterleaved != 0
        let sourceChannels = Int(format.mChannelsPerFrame)
        var pcm = Data(count: frames * Self.channels * MemoryLayout<Int16>.size)

        let converted = (try? sampleBuffer.withAudioBufferList { list, _ -> Bool in
            pcm.withUnsafeMutableBytes { raw in
                let out = raw.bindMemory(to: Int16.self)
                func sample(_ value: Float) -> Int16 { Int16(max(-1, min(1, value)) * 32767) }
                for channel in 0..<Self.channels {
                    let source = min(channel, sourceChannels - 1)  // mono → both ears
                    if nonInterleaved {
                        guard source < list.count, let data = list[source].mData?.assumingMemoryBound(to: Float.self)
                        else { return false }
                        for frame in 0..<frames { out[frame * Self.channels + channel] = sample(data[frame]) }
                    } else {
                        guard let data = list[0].mData?.assumingMemoryBound(to: Float.self) else { return false }
                        for frame in 0..<frames {
                            out[frame * Self.channels + channel] = sample(data[frame * sourceChannels + source])
                        }
                    }
                }
                return true
            }
        }) ?? false
        guard converted else { return }

        let pts = CMTimeConvertScale(sampleBuffer.presentationTimeStamp, timescale: 1_000_000, method: .default)
        onChunk?(pcm, UInt64(max(pts.value, 0)))
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        log("Mac audio capture stopped: \(error.localizedDescription)")
        onStop?()
    }
}

/// Mutes the Mac's speakers while the Quest plays its sound, and puts them back afterwards — including
/// on Ctrl-C. Follows the default output device, so switching to headphones mid-way doesn't double the sound.
final class MacSpeakers: @unchecked Sendable {
    static let shared = MacSpeakers()

    private let lock = NSLock()
    private var muted: (device: AudioDeviceID, wasMuted: UInt32)?
    private var wanted = false
    private var listening = false

    func mute() {
        lock.withLock {
            wanted = true
            muteDefaultDevice()
            if !listening {
                listening = true
                var address = Self.defaultOutputAddress
                AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &address, nil) { [weak self] _, _ in
                    self?.defaultDeviceChanged()
                }
            }
        }
    }

    func restore() {
        lock.withLock {
            wanted = false
            restoreDevice()
        }
    }

    private func defaultDeviceChanged() {
        lock.withLock {
            guard wanted else { return }
            restoreDevice()
            muteDefaultDevice()
        }
    }

    private func muteDefaultDevice() {
        let device = Self.defaultOutputDevice()
        var address = Self.muteAddress
        var settable: DarwinBoolean = false
        guard device != 0, AudioObjectIsPropertySettable(device, &address, &settable) == noErr, settable.boolValue else {
            log("This Mac output can't be muted automatically; turn it down if you hear the sound twice.")
            return
        }
        var current: UInt32 = 0
        var size = UInt32(MemoryLayout<UInt32>.size)
        AudioObjectGetPropertyData(device, &address, 0, nil, &size, &current)
        var on: UInt32 = 1
        if AudioObjectSetPropertyData(device, &address, 0, nil, size, &on) == noErr {
            muted = (device, current)
        }
    }

    private func restoreDevice() {
        guard let muted else { return }
        var address = Self.muteAddress
        var value = muted.wasMuted
        AudioObjectSetPropertyData(muted.device, &address, 0, nil, UInt32(MemoryLayout<UInt32>.size), &value)
        self.muted = nil
    }

    private static var defaultOutputAddress = AudioObjectPropertyAddress(
        mSelector: kAudioHardwarePropertyDefaultOutputDevice, mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain)

    private static var muteAddress = AudioObjectPropertyAddress(
        mSelector: kAudioDevicePropertyMute, mScope: kAudioDevicePropertyScopeOutput,
        mElement: kAudioObjectPropertyElementMain)

    private static func defaultOutputDevice() -> AudioDeviceID {
        var address = defaultOutputAddress
        var device = AudioDeviceID(0)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &device)
        return device
    }
}

/// Where the Mac's sound goes: the Quest connection that asked for it most recently. Capture runs, and the
/// Mac's speakers stay muted, only while one is attached.
final class AudioHub: @unchecked Sendable {
    static let shared = AudioHub()

    private let lock = NSLock()
    private var capture: SystemAudio?
    private var owner: ObjectIdentifier?
    private var sink: ((Data, UInt64) -> Void)?

    /// Starts (or takes over) sending the Mac's sound to `sink`. Returns the error if capture couldn't start.
    func attach(_ owner: AnyObject, muteMac: Bool, sink: @escaping (Data, UInt64) -> Void) async -> Error? {
        let needsCapture = lock.withLock { () -> Bool in
            self.owner = ObjectIdentifier(owner)
            self.sink = sink
            return capture == nil
        }
        if needsCapture {
            do {
                try await startCapture()
            } catch {
                return error
            }
        }
        if muteMac { MacSpeakers.shared.mute() }
        return nil
    }

    private func startCapture() async throws {
        let capture = SystemAudio()
        capture.onChunk = { [weak self] pcm, ptsUs in
            self?.lock.withLock { self?.sink }?(pcm, ptsUs)
        }
        // macOS sometimes interrupts a capture. The Quest is still listening (and the Mac's speakers are muted),
        // so start a new one rather than leave everything silent.
        capture.onStop = { [weak self] in self?.restartCapture() }
        try await capture.start()
        lock.withLock { self.capture = capture }
    }

    private func restartCapture() {
        let stillWanted = lock.withLock { () -> Bool in
            capture = nil
            return owner != nil
        }
        guard stillWanted else { return }
        Task {
            try? await Task.sleep(for: .seconds(1))
            guard lock.withLock({ owner != nil && capture == nil }) else { return }
            do {
                try await startCapture()
                log("Mac audio capture restarted")
            } catch {
                log("Couldn't restart the Mac audio capture: \(error.localizedDescription); trying again")
                restartCapture()
            }
        }
    }

    func detach(_ owner: AnyObject) {
        let stopping: SystemAudio? = lock.withLock {
            guard self.owner == ObjectIdentifier(owner) else { return nil }
            self.owner = nil
            sink = nil
            defer { capture = nil }
            return capture
        }
        guard let stopping else { return }
        stopping.stop()
        MacSpeakers.shared.restore()
    }
}
