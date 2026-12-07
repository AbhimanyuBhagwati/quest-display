import CoreVideo
import Foundation
import VideoToolbox

/// Sharp when still, smooth in motion.
///
/// Full-resolution frames (e.g. 3600×2338) give perfect text but encode at only ~28 fps; 2560-wide frames on the
/// encoder's fast setting keep 60 fps with ~11 ms encodes and look nearly as good while things move. So:
/// - still, or occasional changes (typing, a blinking cursor): full resolution;
/// - sustained motion (≥ 4 frames within 100 ms: scrolling, dragging, video): the smaller "motion" size;
/// - once motion stops for 150 ms: back to full resolution with a key frame, then refinement passes (the same
///   picture encoded again, each adding detail — +2.7 dB on text for the first two).
///
/// Without a motion size (Movie mode, or `--quality native`) every frame goes to the one "still" encoder.
///
/// Switching size needs a key frame, and frames still coming out of the encoder we switched away from are
/// dropped, so the Quest never sees sizes mixed up. The Quest decoder is told the largest size up front
/// (STREAM_INFO), so it changes size without restarting.
final class AdaptiveEncoder: @unchecked Sendable {
    let stillSize: (width: Int, height: Int)
    let motionSize: (width: Int, height: Int)?

    /// Encoded frame, and the size it was encoded at.
    var onEncoded: ((EncodedFrame, Int, Int) -> Void)?

    private let still: VideoEncoder
    private let motion: VideoEncoder?
    private let lock = NSLock()
    private var active: VideoEncoder
    private var latest: CVPixelBuffer?
    private var recentFrames: [UInt64] = []
    private var lastFrameUs: UInt64 = 0
    private var refinePasses = Int.max  // nothing to refine until a frame arrives

    private var scaler: VTPixelTransferSession?
    private var scaledPool: CVPixelBufferPool?
    private let timer: DispatchSourceTimer
    private let passes: Int

    private static let pauseUs: UInt64 = 150_000

    /// `fastStill`: the still encoder uses the fast setting too (Movie mode: every frame, at one size). The motion
    /// encoder always does: in motion, frame rate matters more than the last decibel.
    init(codec: VideoCodec, stillSize: (width: Int, height: Int), motionSize: (width: Int, height: Int)?, fps: Int,
         fastStill: Bool = false, refinePasses: Int = 2, bitrateMbps: ((width: Int, height: Int)) -> Double) throws {
        self.stillSize = stillSize
        self.motionSize = motionSize
        passes = refinePasses
        still = try VideoEncoder(codec: codec, width: stillSize.width, height: stillSize.height, fps: fps,
                                 bitrateMbps: bitrateMbps(stillSize), fast: fastStill)
        motion = try motionSize.map {
            try VideoEncoder(codec: codec, width: $0.width, height: $0.height, fps: fps, bitrateMbps: bitrateMbps($0),
                             fast: true)
        }
        active = still
        timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "adaptive", qos: .userInteractive))

        for encoder in [still, motion].compactMap({ $0 }) {
            encoder.onEncoded = { [weak self, weak encoder] frame in
                guard let self, let encoder else { return }
                // Late output from the encoder we switched away from: its size no longer matches.
                guard self.lock.withLock({ self.active === encoder }) else { return }
                self.onEncoded?(frame, encoder.width, encoder.height)
            }
        }
        if let motionSize {
            VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &scaler)
            if let scaler {
                // Average the pixels being dropped, rather than skip them: small text keeps its weight.
                VTSessionSetProperty(scaler, key: kVTPixelTransferPropertyKey_DownsamplingMode,
                                     value: kVTDownsamplingMode_Average)
            }
            let attributes: [String: Any] = [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                kCVPixelBufferWidthKey as String: motionSize.width,
                kCVPixelBufferHeightKey as String: motionSize.height,
                kCVPixelBufferIOSurfacePropertiesKey as String: [String: Any](),
            ]
            CVPixelBufferPoolCreate(nil, nil, attributes as CFDictionary, &scaledPool)
        }

        timer.schedule(deadline: .now() + .milliseconds(50), repeating: .milliseconds(50))
        timer.setEventHandler { [weak self] in self?.settle() }
        timer.resume()
    }

    func stop() {
        timer.cancel()
    }

    func requestKeyFrame() {
        lock.withLock { active }.requestKeyFrame()
    }

    /// A new picture from the capture.
    func frameCaptured(_ pixelBuffer: CVPixelBuffer, ptsUs: UInt64) {
        let now = HostClock.nowMicros()
        let (encoder, switched): (VideoEncoder, Bool) = lock.withLock {
            latest = pixelBuffer
            lastFrameUs = now
            refinePasses = 0
            recentFrames.append(now)
            recentFrames.removeAll { now - $0 > 100_000 }
            let next = motion != nil && recentFrames.count >= 4 ? motion! : active
            let switched = next !== active
            active = next
            return (next, switched)
        }
        if encoder === motion {
            guard let scaled = scaled(pixelBuffer) else { return }
            encoder.encode(scaled, ptsUs: ptsUs, forceKeyFrame: switched)
        } else {
            encoder.encode(pixelBuffer, ptsUs: ptsUs, forceKeyFrame: switched)
        }
    }

    /// Every 50 ms: once the picture has been still for a moment, go (back) to full resolution and sharpen it.
    private func settle() {
        let now = HostClock.nowMicros()
        let work: (CVPixelBuffer, Bool)? = lock.withLock {
            guard refinePasses < passes, now - lastFrameUs > Self.pauseUs, let latest else { return nil }
            let switched = active !== still
            active = still
            if switched {
                refinePasses = 0  // the key frame at full size, then the refinement passes
            } else {
                refinePasses += 1
            }
            lastFrameUs = now  // the next pass waits another pause
            return (latest, switched)
        }
        if let (frame, switched) = work {
            still.encode(frame, ptsUs: now, forceKeyFrame: switched)
        }
    }

    private func scaled(_ source: CVPixelBuffer) -> CVPixelBuffer? {
        guard let scaler, let scaledPool else { return nil }
        var output: CVPixelBuffer?
        guard CVPixelBufferPoolCreatePixelBuffer(nil, scaledPool, &output) == kCVReturnSuccess, let output else { return nil }
        CVBufferPropagateAttachments(source, output)
        return VTPixelTransferSessionTransferImage(scaler, from: source, to: output) == noErr ? output : nil
    }
}
