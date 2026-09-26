package dev.questdisplay.receiver

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.SystemClock
import android.util.Log
import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket

private const val TAG = "QuestDisplay"

/**
 * The Mac's sound on the Quest's speakers. One connection for the whole app, shared by every screen:
 * a screen calls [acquire] when it shows and [release] when it goes. While it plays, the Mac mutes its own
 * speakers (and restores them when the last screen closes).
 */
object QuestAudio {
    private var users = 0
    private var client: AudioClient? = null

    @Synchronized
    fun acquire() {
        if (users++ == 0) client = AudioClient().also { it.start() }
    }

    @Synchronized
    fun release() {
        if (users == 0) return
        if (--users == 0) {
            client?.shutdown()
            client = null
        }
    }
}

/**
 * Plays raw 16-bit PCM from the Mac through a low-latency AudioTrack, keeping only ~40 ms queued: enough to
 * ride out a USB hiccup, little enough to stay in step with the picture. If it falls further behind, it drops
 * a chunk to catch up rather than drift.
 */
class AudioClient : Thread("audio-client") {
    @Volatile private var running = true
    @Volatile private var socket: Socket? = null

    private var track: AudioTrack? = null
    private var sampleRate = 48_000
    private var bytesPerFrame = 4
    private var framesWritten = 0L
    private var playing = false

    fun shutdown() {
        running = false
        runCatching { socket?.close() }
    }

    override fun run() {
        while (running) {
            try {
                Socket().use { s ->
                    socket = s
                    s.tcpNoDelay = true
                    s.connect(InetSocketAddress("127.0.0.1", PORT), 1000)
                    s.getOutputStream().write(helloMessage(KIND_AUDIO, 0))
                    receive(DataInputStream(BufferedInputStream(s.getInputStream(), 1 shl 14)))
                }
            } catch (_: IOException) {
                // Not connected yet, or the Mac went away; try again shortly.
            } finally {
                socket = null
                closeTrack()
            }
            if (running) SystemClock.sleep(1000)
        }
    }

    private fun receive(input: DataInputStream) {
        var buffer = ByteArray(8192)
        while (running) {
            val type = input.readUnsignedByte()
            val length = input.readInt()
            when (type) {
                MSG_AUDIO_FORMAT -> openTrack(input.readInt(), input.readUnsignedByte())
                MSG_AUDIO -> {
                    input.readLong()  // pts: the chunks arrive in order and are played at once
                    val size = length - 8
                    if (buffer.size < size) buffer = ByteArray(size)
                    input.readFully(buffer, 0, size)
                    play(buffer, size)
                }
                MSG_STREAM_END -> {
                    Log.i(TAG, "Mac sound: ${input.readString16()}")
                    running = false
                    return
                }
                else -> input.readFully(ByteArray(length))
            }
        }
    }

    private fun openTrack(rate: Int, channels: Int) {
        closeTrack()
        sampleRate = rate
        bytesPerFrame = 2 * channels
        val channelMask = if (channels == 1) AudioFormat.CHANNEL_OUT_MONO else AudioFormat.CHANNEL_OUT_STEREO
        val minimum = AudioTrack.getMinBufferSize(rate, channelMask, AudioFormat.ENCODING_PCM_16BIT)
        track = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setSampleRate(rate)
                    .setChannelMask(channelMask)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .build()
            )
            .setTransferMode(AudioTrack.MODE_STREAM)
            .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
            .setBufferSizeInBytes(maxOf(minimum, rate * bytesPerFrame * MAX_QUEUED_MS / 1000))
            .build()
        framesWritten = 0
        playing = false
        Log.i(TAG, "Playing the Mac's sound: $rate Hz, $channels ch")
    }

    private fun play(data: ByteArray, size: Int) {
        val track = track ?: return
        val played = track.playbackHeadPosition.toLong() and 0xFFFFFFFFL
        val queuedMs = (framesWritten - played) * 1000 / sampleRate
        if (playing && queuedMs > MAX_QUEUED_MS) return  // behind: skip this chunk to catch up
        val written = track.write(data, 0, size, AudioTrack.WRITE_NON_BLOCKING)
        if (written > 0) framesWritten += written / bytesPerFrame
        if (!playing && framesWritten * 1000 / sampleRate >= START_MS) {
            track.play()
            playing = true
        }
    }

    private fun closeTrack() {
        track?.run {
            runCatching { stop() }
            release()
        }
        track = null
    }

    private companion object {
        /** Buffered before starting, so the first USB hiccup doesn't cause a gap. */
        const val START_MS = 40

        /** Beyond this the sound lags the picture noticeably; drop chunks to catch up. */
        const val MAX_QUEUED_MS = 80
    }
}
