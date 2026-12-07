package dev.questdisplay.receiver

import android.os.SystemClock
import android.util.Log
import android.view.Surface
import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.IOException
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.nio.ByteBuffer
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

private const val TAG = "QuestDisplay"
private const val WAITING = "Waiting for your Mac… run scripts/run.sh (tap to hide)"

/**
 * One display stream for one Quest window.
 *
 * `adb reverse tcp:28200 tcp:28200` makes the Mac's port appear on the Quest's own localhost, so this is
 * a plain TCP socket to 127.0.0.1 over the USB cable — no Wi-Fi involved.
 */
class StreamClient(
    surface: Surface,
    private val kind: Int,
    private val target: Int,
    private val listener: Listener,
    @Volatile private var profile: Int = PROFILE_STANDARD,
) : Thread("stream-client") {
    interface Listener {
        fun onStatus(text: String)
        fun onVideoSize(width: Int, height: Int)
        fun onEnded(reason: String)
    }

    @Volatile private var running = true
    @Volatile private var restarting = false
    @Volatile private var socket: Socket? = null
    @Volatile private var output: OutputStream? = null

    private val decoder = VideoDecoder(surface, ::onFrameRendered)
    private var frameBuffer = ByteArray(1 shl 20)
    private val ack = ByteBuffer.allocate(17)

    private var streamInfo = ""
    private var statsSince = 0L
    private val framesShown = AtomicInteger()
    private val questUsTotal = AtomicLong()

    /** Reconnects with another profile: the Mac sets up a new encoder for it (a moment of the last frame). */
    fun restart(profile: Int) {
        if (profile == this.profile) return
        this.profile = profile
        restarting = true
        runCatching { socket?.close() }
    }

    fun shutdown() {
        running = false
        runCatching { socket?.close() }
        join(1000)
        decoder.close()
    }

    override fun run() {
        while (running) {
            listener.onStatus(WAITING)
            try {
                Socket().use { s ->
                    socket = s
                    s.tcpNoDelay = true
                    s.connect(InetSocketAddress("127.0.0.1", PORT), 1000)
                    output = s.getOutputStream()
                    write(helloMessage(kind, target, profile))
                    receive(DataInputStream(BufferedInputStream(s.getInputStream(), 1 shl 16)))
                }
            } catch (e: IOException) {
                if (running) Log.d(TAG, "Connection ended: ${e.message}")
            } finally {
                output = null
                socket = null
                decoder.release()
            }
            if (running && !restarting) SystemClock.sleep(500)
            restarting = false
        }
    }

    private fun receive(input: DataInputStream) {
        var firstMessage = true
        statsSince = SystemClock.elapsedRealtime()
        while (running) {
            val type = input.readUnsignedByte()
            if (firstMessage) {
                listener.onStatus("Connected over USB — waiting for the first frame…")
                firstMessage = false
            }
            val length = input.readInt()
            when (type) {
                MSG_CONFIG -> {
                    val codec = input.readUnsignedByte()
                    val width = input.readInt()
                    val height = input.readInt()
                    val parameterSets = ByteArray(length - 9).also { input.readFully(it) }
                    if (decoder.configure(codec, width, height, parameterSets)) {
                        listener.onVideoSize(width, height)
                        streamInfo = "$width×$height ${if (codec == CODEC_HEVC) "HEVC" else "H.264"}"
                    }
                }
                MSG_FRAME -> {
                    val ptsUs = input.readLong()
                    val flags = input.readUnsignedByte()
                    val size = length - 9
                    if (frameBuffer.size < size) frameBuffer = ByteArray(size * 2)
                    input.readFully(frameBuffer, 0, size)
                    decoder.decode(
                        frameBuffer, size, ptsUs, flags and FLAG_KEY_FRAME != 0, SystemClock.elapsedRealtimeNanos()
                    )
                }
                MSG_STREAM_INFO -> decoder.setMaxSize(input.readInt(), input.readInt())
                MSG_STREAM_END -> {
                    running = false
                    listener.onEnded(input.readString16())
                    return
                }
                else -> input.readFully(ByteArray(length))
            }
            updateStatus()
        }
    }

    /** Tells the Mac the frame is on screen, so it can measure the full end-to-end latency. */
    private fun onFrameRendered(ptsUs: Long, questUs: Int) {
        framesShown.incrementAndGet()
        questUsTotal.addAndGet(questUs.toLong())
        ack.clear()
        ack.put(MSG_ACK.toByte()).putInt(12).putLong(ptsUs).putInt(questUs)
        write(ack.array())
    }

    private fun write(bytes: ByteArray) {
        val out = output ?: return
        try {
            synchronized(out) { out.write(bytes) }
        } catch (_: IOException) {
            // The read loop notices the broken connection and reconnects.
        }
    }

    private fun updateStatus() {
        val now = SystemClock.elapsedRealtime()
        if (now - statsSince < 1000) return
        val frames = framesShown.getAndSet(0)
        val questUs = questUsTotal.getAndSet(0)
        val fps = frames * 1000.0 / (now - statsSince)
        val decodeMs = if (frames > 0) questUs / frames / 1000.0 else 0.0
        statsSince = now
        listener.onStatus(
            String.format(
                "USB · %s · %.0f fps · decode %.1f ms (tap to hide)", streamInfo, fps, decodeMs
            )
        )
    }
}
