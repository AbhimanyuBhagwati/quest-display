package dev.questdisplay.receiver

import android.media.MediaCodec
import android.media.MediaCodecInfo.CodecCapabilities
import android.media.MediaFormat
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Log
import android.view.Surface
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

private const val TAG = "QuestDisplay"

/**
 * Hardware decoder that renders straight to the panel's Surface, tuned for latency:
 * the video goes decoder → display with no extra GPU pass, low-latency mode is on, the decoder runs at
 * full clock, and every frame is shown the moment it's decoded (no playback buffer).
 */
class VideoDecoder(
    private val surface: Surface,
    private val onRendered: (ptsUs: Long, questUs: Int) -> Unit,
) {
    private val callbackThread = HandlerThread("decoder").apply { start() }
    private val handler = Handler(callbackThread.looper)

    @Volatile private var codec: MediaCodec? = null
    private var codecType = 0
    private var width = 0
    private var height = 0
    private var parameterSets = ByteArray(0)
    private var pendingParameterSets: ByteArray? = null

    // The stream changes size (full resolution when still, smaller in motion). Set up for the largest, the
    // decoder switches size in place at key frames (adaptive playback) instead of being restarted.
    @Volatile private var announcedWidth = 0
    @Volatile private var announcedHeight = 0
    private var capacityWidth = 0
    private var capacityHeight = 0
    private var adaptive = false

    /** The largest size the stream will use (STREAM_INFO), before its first CONFIG. */
    fun setMaxSize(width: Int, height: Int) {
        announcedWidth = width
        announcedHeight = height
    }

    private val freeInputs = LinkedBlockingQueue<Int>()
    private val arrivalNs = ConcurrentHashMap<Long, Long>()

    /** Returns true if the picture size changed (the decoder was created, or switched size in place). */
    fun configure(codecType: Int, width: Int, height: Int, parameterSets: ByteArray): Boolean {
        if (codec != null && codecType == this.codecType && parameterSets.contentEquals(this.parameterSets)) return false
        if (codec != null && codecType == this.codecType && adaptive && width <= capacityWidth && height <= capacityHeight) {
            // New size within what the decoder was set up for: hand it the new parameter sets with the next key frame.
            val resized = width != this.width || height != this.height
            this.width = width
            this.height = height
            this.parameterSets = parameterSets
            pendingParameterSets = parameterSets
            if (resized) Log.i(TAG, "Now ${width}x$height (same decoder)")
            return resized
        }

        release()
        val mime = if (codecType == CODEC_HEVC) MediaFormat.MIMETYPE_VIDEO_HEVC else MediaFormat.MIMETYPE_VIDEO_AVC
        val decoder = MediaCodec.createDecoderByType(mime)
        val capabilities = decoder.codecInfo.getCapabilitiesForType(mime)
        capacityWidth = maxOf(width, announcedWidth)
        capacityHeight = maxOf(height, announcedHeight)
        adaptive = capabilities.isFeatureSupported(CodecCapabilities.FEATURE_AdaptivePlayback)
        val format = MediaFormat.createVideoFormat(mime, width, height).apply {
            if (adaptive) {
                setInteger(MediaFormat.KEY_MAX_WIDTH, capacityWidth)
                setInteger(MediaFormat.KEY_MAX_HEIGHT, capacityHeight)
            }
            setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, capacityWidth * capacityHeight)
            setInteger(MediaFormat.KEY_PRIORITY, 0) // real-time
            if (decoder.codecInfo.getCapabilitiesForType(mime).isFeatureSupported(CodecCapabilities.FEATURE_LowLatency)) {
                setInteger(MediaFormat.KEY_LOW_LATENCY, 1)
            }
            // Qualcomm's own switch for the same thing (the Quest 3 uses a Snapdragon XR2 Gen 2).
            setInteger("vendor.qti-ext-dec-low-latency.enable", 1)
            // Run the decoder at full clock rather than just fast enough for the frame rate: each frame comes out
            // sooner. (Decode time follows frame size: ~9 ms for a typical desktop update, ~20 ms for a 230 KB
            // film frame, at the default clocks.)
            setInteger(MediaFormat.KEY_OPERATING_RATE, Short.MAX_VALUE.toInt())
        }
        decoder.setCallback(callback, handler)
        codec = decoder
        try {
            decoder.configure(format, surface, null, 0)
        } catch (e: Exception) {
            Log.w(TAG, "Decoder refused full clock (${e.message}); using its default")
            format.removeKey(MediaFormat.KEY_OPERATING_RATE)
            decoder.reset()
            decoder.setCallback(callback, handler)
            decoder.configure(format, surface, null, 0)
        }
        decoder.start()

        this.codecType = codecType
        this.width = width
        this.height = height
        this.parameterSets = parameterSets
        pendingParameterSets = parameterSets
        Log.i(TAG, "Decoding ${width}x$height with ${decoder.name}" +
            if (adaptive) " (switches size in place, up to ${capacityWidth}x$capacityHeight)" else "")
        return true
    }

    fun decode(data: ByteArray, size: Int, ptsUs: Long, keyFrame: Boolean, receivedAtNs: Long) {
        val decoder = codec ?: return // no CONFIG yet
        pendingParameterSets?.let {
            queue(decoder, it, it.size, 0, MediaCodec.BUFFER_FLAG_CODEC_CONFIG)
            pendingParameterSets = null
        }
        if (arrivalNs.size > 240) arrivalNs.clear() // frames the decoder skipped never come back
        arrivalNs[ptsUs] = receivedAtNs
        queue(decoder, data, size, ptsUs, if (keyFrame) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0)
    }

    private fun queue(decoder: MediaCodec, data: ByteArray, size: Int, ptsUs: Long, flags: Int) {
        val index = freeInputs.poll(1, TimeUnit.SECONDS) ?: throw IOException("Decoder stopped accepting input")
        val buffer = decoder.getInputBuffer(index) ?: throw IOException("Decoder input buffer missing")
        if (size > buffer.capacity()) {
            Log.w(TAG, "Frame of $size bytes exceeds decoder buffer (${buffer.capacity()}), skipping")
            decoder.queueInputBuffer(index, 0, 0, ptsUs, 0)
            return
        }
        buffer.clear()
        buffer.put(data, 0, size)
        decoder.queueInputBuffer(index, 0, size, ptsUs, flags)
    }

    /** Stops the current decoder; the next [configure] starts a fresh one. */
    fun release() {
        val decoder = codec ?: return
        codec = null
        runCatching { decoder.stop() }
        runCatching { decoder.release() }
        freeInputs.clear()
        arrivalNs.clear()
        pendingParameterSets = null
    }

    fun close() {
        release()
        callbackThread.quitSafely()
    }

    private val callback = object : MediaCodec.Callback() {
        override fun onInputBufferAvailable(mc: MediaCodec, index: Int) {
            if (mc === codec) freeInputs.offer(index)
        }

        override fun onOutputBufferAvailable(mc: MediaCodec, index: Int, info: MediaCodec.BufferInfo) {
            if (mc !== codec) return
            val isFrame = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0
            try {
                // Show it at the next vsync — no waiting on timestamps.
                if (isFrame) mc.releaseOutputBuffer(index, System.nanoTime()) else mc.releaseOutputBuffer(index, false)
            } catch (e: IllegalStateException) {
                return // decoder was released meanwhile
            }
            if (!isFrame) return
            val arrived = arrivalNs.remove(info.presentationTimeUs) ?: return
            onRendered(info.presentationTimeUs, ((SystemClock.elapsedRealtimeNanos() - arrived) / 1000).toInt())
        }

        override fun onError(mc: MediaCodec, e: MediaCodec.CodecException) {
            Log.e(TAG, "Decoder error", e)
        }

        override fun onOutputFormatChanged(mc: MediaCodec, format: MediaFormat) {}
    }
}
