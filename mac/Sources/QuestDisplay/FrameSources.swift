 import CoreMedia
import CoreVideo
import Foundation
import ScreenCaptureKit

/// Something that produces frames to stream: a display, or a test pattern.
protocol FrameSource: AnyObject {
    var width: Int { get }
    var height: Int { get }
    /// Called with each new frame and the host-clock time (µs) it was on screen.
    var onFrame: ((CVPixelBuffer, UInt64) -> Void)? { get set }
    /// Called if the source stops by itself (e.g. its desktop was removed).
    var onStop: (() -> Void)? { get set }
    /// The most recent frame. Re-sent as a key frame when the Quest (re)connects, so a static screen
    /// shows up immediately instead of waiting for something to change.
    var latestFrame: CVPixelBuffer? { get }
    func start(fps: Int) async throws
    func stop()
}

/// Captures one display with ScreenCaptureKit. Frames only arrive when the content changes, so an idle desktop
/// costs (almost) nothing to encode, send or decode.
final class ScreenCapturer: NSObject, FrameSource, SCStreamOutput, SCStreamDelegate {
    let width: Int
    let height: Int
    var onFrame: ((CVPixelBuffer, UInt64) -> Void)?
    var onStop: (() -> Void)?
    var latestFrame: CVPixelBuffer? { lock.withLock { latest } }

    private let filter: SCContentFilter
    private let lock = NSLock()
    private var latest: CVPixelBuffer?
    private var stream: SCStream?
    private var fps = 60
    private let queue = DispatchQueue(label: "capture", qos: .userInteractive)

    init(filter: SCContentFilter, width: Int, height: Int) {
        self.filter = filter
        self.width = width
        self.height = height
        super.init()
    }

    func start(fps: Int) async throws {
        self.fps = fps
        let stream = SCStream(filter: filter, configuration: makeConfiguration(), delegate: self)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        try await stream.startCapture()
        self.stream = stream
    }

    func stop() {
        onStop = nil
        stream?.stopCapture { _ in }
        stream = nil
    }

    private func makeConfiguration() -> SCStreamConfiguration {
        let config = SCStreamConfiguration()
        config.width = width
        config.height = height
        config.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
        config.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        config.colorMatrix = kCVImageBufferYCbCrMatrix_ITU_R_709_2
        // sRGB, like the Mac's own UI: captured greys match the screen exactly. (Rec.709 re-encoded every tone:
        // 10 % grey came out as 14 %, 30 % as 34 %.)
        config.colorSpaceName = CGColorSpace.sRGB
        config.showsCursor = true
        config.queueDepth = 5
        return config
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen,
              let pixelBuffer = sampleBuffer.imageBuffer,
              let attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false)
                as? [[SCStreamFrameInfo: Any]],
              let info = attachments.first,
              let rawStatus = info[.status] as? Int,
              SCFrameStatus(rawValue: rawStatus) == .complete
        else { return }

        let displayTicks = (info[.displayTime] as? NSNumber)?.uint64Value ?? mach_absolute_time()
        lock.withLock { latest = pixelBuffer }
        onFrame?(pixelBuffer, HostClock.micros(fromMachTicks: displayTicks))
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        onStop?()
    }
}

/// A bar over a gradient, for testing the USB pipeline without Screen Recording permission. It moves for 2 s, then
/// holds still for 2 s, so the switch between the motion and full-resolution sizes gets exercised too.
final class TestPattern: FrameSource {
    let width: Int
    let height: Int
    var onFrame: ((CVPixelBuffer, UInt64) -> Void)?
    var onStop: (() -> Void)?
    var latestFrame: CVPixelBuffer? { lock.withLock { latest } }

    private let lock = NSLock()
    private var latest: CVPixelBuffer?
    private var pool: CVPixelBufferPool?
    private var gradient: [UInt8] = []
    private var timer: DispatchSourceTimer?
    private let queue = DispatchQueue(label: "test-pattern", qos: .userInteractive)
    private var frameIndex = 0
    private var fps = 60

    init(width: Int, height: Int) {
        self.width = width & ~1
        self.height = height & ~1
        makePool()
    }

    func start(fps: Int) async throws {
        self.fps = fps
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now(), repeating: 1.0 / Double(fps), leeway: .milliseconds(1))
        timer.setEventHandler { [weak self] in self?.renderFrame() }
        timer.resume()
        self.timer = timer
    }

    func stop() {
        timer?.cancel()
        timer = nil
    }

    private func makePool() {
        gradient = (0..<width).map { UInt8(16 + $0 * 200 / max(width, 1)) }
        let attributes: [String: Any] = [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
            kCVPixelBufferWidthKey as String: width,
            kCVPixelBufferHeightKey as String: height,
            kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any](),
        ]
        pool = nil
        CVPixelBufferPoolCreate(nil, nil, attributes as CFDictionary, &pool)
    }

    private func renderFrame() {
        let second = frameIndex / fps
        frameIndex += 1
        if second % 4 >= 2 { return }  // holding still: nothing new to send
        guard let pool else { return }
        var buffer: CVPixelBuffer?
        guard CVPixelBufferPoolCreatePixelBuffer(nil, pool, &buffer) == kCVReturnSuccess, let buffer else { return }

        CVPixelBufferLockBaseAddress(buffer, [])
        var row = gradient
        let barWidth = max(width / 40, 8)
        let barX = frameIndex * width / (fps * 2) % width  // one sweep every 2 seconds
        for x in barX..<min(barX + barWidth, width) { row[x] = 235 }

        let luma = CVPixelBufferGetBaseAddressOfPlane(buffer, 0)!
        let lumaStride = CVPixelBufferGetBytesPerRowOfPlane(buffer, 0)
        for y in 0..<height { memcpy(luma + y * lumaStride, row, width) }
        let chroma = CVPixelBufferGetBaseAddressOfPlane(buffer, 1)!
        memset(chroma, 128, CVPixelBufferGetBytesPerRowOfPlane(buffer, 1) * height / 2)
        CVPixelBufferUnlockBaseAddress(buffer, [])

        lock.withLock { latest = buffer }
        onFrame?(buffer, HostClock.nowMicros())
    }
}
