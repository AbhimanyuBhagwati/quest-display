import CoreMedia
import Foundation
import VideoToolbox

enum VideoCodec: UInt8 {
    case h264 = 1
    case hevc = 2

    var name: String { self == .hevc ? "HEVC" : "H.264" }
    var codecType: CMVideoCodecType { self == .hevc ? kCMVideoCodecType_HEVC : kCMVideoCodecType_H264 }
}

struct EncodedFrame {
    let ptsUs: UInt64
    let isKeyFrame: Bool
    /// Annex-B parameter sets (VPS/SPS/PPS), present on key frames.
    let parameterSets: Data?
    /// Annex-B access unit.
    let data: Data
    /// Host-clock time (µs) the encoded frame was ready to send.
    let readyUs: UInt64
}

struct EncoderError: Error, CustomStringConvertible {
    let status: OSStatus
    var description: String { "Could not create the hardware video encoder (OSStatus \(status))" }
}

private let startCode: [UInt8] = [0, 0, 0, 1]

/// Hardware (Apple media engine) encoder configured for latency: no frame reordering (no B-frames), one frame
/// in flight, and key frames only on demand. Two settings:
///
/// - text (default): low-latency rate control in real-time mode. Best for text: on scrolling code it gives
///   ~1–5 dB more than `fast` from a quarter of the bits. But it encodes slowly (M3 Max: 2560 wide ~48 fps,
///   3600×2338 ~28 fps), because in this mode the media engine stays at a low clock.
/// - fast: ordinary rate control, not real-time. The engine runs flat out: 2560 wide ~82 fps in ~11 ms, 2880 wide
///   ~67 fps, with the same picture quality on video (within 0.6 dB). Neither setting holds frames back.
final class VideoEncoder: @unchecked Sendable {  // VideoToolbox serializes its callbacks; shared state is locked
    let codec: VideoCodec
    let width: Int
    let height: Int
    let fast: Bool
    let lowLatencyRateControl: Bool
    var onEncoded: ((EncodedFrame) -> Void)?

    private let session: VTCompressionSession
    private let lock = NSLock()
    private var keyFrameRequested = false
    private var lastPtsUs: UInt64 = 0
    private var nalLengthSize = 4

    init(codec: VideoCodec, width: Int, height: Int, fps: Int, bitrateMbps: Double, fast: Bool = false) throws {
        self.codec = codec
        self.width = width
        self.height = height
        self.fast = fast

        func createSession(lowLatency: Bool) -> VTCompressionSession? {
            var spec: [CFString: Any] = [kVTVideoEncoderSpecification_RequireHardwareAcceleratedVideoEncoder: true]
            if lowLatency { spec[kVTVideoEncoderSpecification_EnableLowLatencyRateControl] = true }
            var session: VTCompressionSession?
            let status = VTCompressionSessionCreate(
                allocator: nil, width: Int32(width), height: Int32(height), codecType: codec.codecType,
                encoderSpecification: spec as CFDictionary, imageBufferAttributes: nil,
                compressedDataAllocator: nil, outputCallback: nil, refcon: nil, compressionSessionOut: &session)
            return status == noErr ? session : nil
        }

        // Low-latency rate control isn't available for every codec/OS combination; fall back without it.
        if !fast, let session = createSession(lowLatency: true) {
            self.session = session
            lowLatencyRateControl = true
        } else if let session = createSession(lowLatency: false) {
            self.session = session
            lowLatencyRateControl = false
        } else {
            throw EncoderError(status: -1)
        }

        let session = self.session
        func set(_ key: CFString, _ value: CFTypeRef) {
            VTSessionSetProperty(session, key: key, value: value)
        }
        set(kVTCompressionPropertyKey_RealTime, fast ? kCFBooleanFalse : kCFBooleanTrue)
        if fast { set(kVTCompressionPropertyKey_PrioritizeEncodingSpeedOverQuality, kCFBooleanTrue) }
        set(kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse)
        set(kVTCompressionPropertyKey_ProfileLevel,
            codec == .hevc ? kVTProfileLevel_HEVC_Main_AutoLevel : kVTProfileLevel_H264_High_AutoLevel)
        set(kVTCompressionPropertyKey_AverageBitRate, NSNumber(value: Int(bitrateMbps * 1_000_000)))
        set(kVTCompressionPropertyKey_ExpectedFrameRate, NSNumber(value: fps))
        set(kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, NSNumber(value: 10))
        set(kVTCompressionPropertyKey_ColorPrimaries, kCMFormatDescriptionColorPrimaries_ITU_R_709_2)
        // Tagged Rec.709, the Quest shows the pixels as they are (measured: sRGB greys arrive within 1–3 levels).
        // An sRGB tag makes it brighten them; an untagged stream behaves like Rec.709.
        set(kVTCompressionPropertyKey_TransferFunction, kCMFormatDescriptionTransferFunction_ITU_R_709_2)
        set(kVTCompressionPropertyKey_YCbCrMatrix, kCMFormatDescriptionYCbCrMatrix_ITU_R_709_2)
        VTCompressionSessionPrepareToEncodeFrames(session)
    }

    deinit {
        VTCompressionSessionInvalidate(session)
    }

    func requestKeyFrame() {
        lock.withLock { keyFrameRequested = true }
    }

    /// Encodes `pixelBuffer`, or — if the encoder is still busy with the previous frame — keeps it as the one to
    /// encode next, replacing any older one waiting. Frames never queue up inside VideoToolbox: when a picture is
    /// too big to encode at the capture rate (above ~5.5 MP at 60 fps on an M3 Max), the frame rate drops during
    /// motion instead of latency growing (a backlog took 3200-wide streams from ~18 ms to ~90 ms behind).
    func encode(_ pixelBuffer: CVPixelBuffer, ptsUs requestedPtsUs: UInt64, forceKeyFrame: Bool = false) {
        let start: Bool = lock.withLock {
            if busy {
                waiting = (pixelBuffer, requestedPtsUs, forceKeyFrame || (waiting?.forceKeyFrame ?? false))
                return false
            }
            busy = true
            return true
        }
        if start { submit(pixelBuffer, ptsUs: requestedPtsUs, forceKeyFrame: forceKeyFrame) }
    }

    private var busy = false
    private var waiting: (pixelBuffer: CVPixelBuffer, ptsUs: UInt64, forceKeyFrame: Bool)?

    private func submit(_ pixelBuffer: CVPixelBuffer, ptsUs requestedPtsUs: UInt64, forceKeyFrame: Bool) {
        let (ptsUs, keyFrame): (UInt64, Bool) = lock.withLock {
            // VideoToolbox needs strictly increasing timestamps (a re-sent frame can be stamped "now").
            let pts = max(requestedPtsUs, lastPtsUs + 1)
            lastPtsUs = pts
            let key = forceKeyFrame || keyFrameRequested
            keyFrameRequested = false
            return (pts, key)
        }
        let properties: CFDictionary? = keyFrame ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil

        let status = VTCompressionSessionEncodeFrame(
            session, imageBuffer: pixelBuffer,
            presentationTimeStamp: CMTime(value: CMTimeValue(ptsUs), timescale: 1_000_000),
            duration: .invalid, frameProperties: properties, infoFlagsOut: nil
        ) { [weak self] status, _, sampleBuffer in
            guard let self else { return }
            if status == noErr, let sampleBuffer { self.emit(sampleBuffer, ptsUs: ptsUs) }
            self.encodeWaiting()
        }
        if status != noErr {
            log("Encode failed (OSStatus \(status))")
            encodeWaiting()
        }
    }

    /// The encoder is free: start on the newest frame that arrived meanwhile, if any.
    private func encodeWaiting() {
        let next: (pixelBuffer: CVPixelBuffer, ptsUs: UInt64, forceKeyFrame: Bool)? = lock.withLock {
            guard let frame = waiting else {
                busy = false
                return nil
            }
            waiting = nil
            return frame
        }
        if let next { submit(next.pixelBuffer, ptsUs: next.ptsUs, forceKeyFrame: next.forceKeyFrame) }
    }

    private func emit(_ sampleBuffer: CMSampleBuffer, ptsUs: UInt64) {
        guard let block = sampleBuffer.dataBuffer, let format = sampleBuffer.formatDescription else { return }
        let attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false) as? [[String: Any]]
        let notSync = attachments?.first?[kCMSampleAttachmentKey_NotSync as String] as? Bool ?? false

        var parameterSets: Data?
        if !notSync {
            guard let sets = readParameterSets(format) else { return }
            parameterSets = sets.data
            nalLengthSize = sets.nalLengthSize
        }

        let length = CMBlockBufferGetDataLength(block)
        var lengthPrefixed = Data(count: length)
        let status = lengthPrefixed.withUnsafeMutableBytes {
            CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length, destination: $0.baseAddress!)
        }
        guard status == kCMBlockBufferNoErr else { return }

        onEncoded?(EncodedFrame(
            ptsUs: ptsUs, isKeyFrame: !notSync, parameterSets: parameterSets,
            data: annexB(lengthPrefixed), readyUs: HostClock.nowMicros()))
    }

    private func readParameterSets(_ format: CMFormatDescription) -> (data: Data, nalLengthSize: Int)? {
        var data = Data()
        var count = 0
        var nalLength: Int32 = 4
        var index = 0
        repeat {
            var pointer: UnsafePointer<UInt8>?
            var size = 0
            let status: OSStatus = switch codec {
            case .hevc:
                CMVideoFormatDescriptionGetHEVCParameterSetAtIndex(
                    format, parameterSetIndex: index, parameterSetPointerOut: &pointer,
                    parameterSetSizeOut: &size, parameterSetCountOut: &count, nalUnitHeaderLengthOut: &nalLength)
            case .h264:
                CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                    format, parameterSetIndex: index, parameterSetPointerOut: &pointer,
                    parameterSetSizeOut: &size, parameterSetCountOut: &count, nalUnitHeaderLengthOut: &nalLength)
            }
            guard status == noErr, let pointer else { return nil }
            data.append(contentsOf: startCode)
            data.append(pointer, count: size)
            index += 1
        } while index < count
        return (data, Int(nalLength))
    }

    /// VideoToolbox emits length-prefixed NAL units; Android's decoders want start codes (Annex-B).
    private func annexB(_ lengthPrefixed: Data) -> Data {
        var out = Data(capacity: lengthPrefixed.count + 32)
        lengthPrefixed.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
            var offset = 0
            while offset + nalLengthSize <= bytes.count {
                var nalSize = 0
                for i in 0..<nalLengthSize { nalSize = nalSize << 8 | Int(bytes[offset + i]) }
                offset += nalLengthSize
                guard nalSize > 0, offset + nalSize <= bytes.count else { break }
                out.append(contentsOf: startCode)
                out.append(contentsOf: UnsafeRawBufferPointer(rebasing: bytes[offset..<offset + nalSize]))
                offset += nalSize
            }
        }
        return out
    }
}
