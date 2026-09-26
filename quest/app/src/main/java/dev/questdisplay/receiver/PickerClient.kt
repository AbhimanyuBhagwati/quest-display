package dev.questdisplay.receiver

import android.os.SystemClock
import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.IOException
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

data class MacDisplay(val id: Int, val width: Int, val height: Int, val name: String, val flags: Int) {
    val isMain get() = flags and DISPLAY_MAIN != 0
    val isDesktop get() = flags and DISPLAY_DESKTOP != 0
}

/** The picker's connection: keeps the display list fresh while it's open, and adds or removes desktops. */
class PickerClient(private val listener: Listener) : Thread("picker-client") {
    interface Listener {
        /** [error] is non-empty when the Mac couldn't do what was asked (e.g. create another desktop). */
        fun onDisplays(displays: List<MacDisplay>, error: String)
        fun onDesktopAdded(id: Int, name: String)
        fun onDisconnected()
    }

    @Volatile private var running = true
    @Volatile private var socket: Socket? = null
    @Volatile private var output: OutputStream? = null

    /** All writes go through here, off the UI thread; it also asks for a fresh list every 2 seconds. */
    private val writer = Executors.newSingleThreadScheduledExecutor()

    fun addDesktop() = send(message(MSG_ADD_DESKTOP, 0))

    fun removeDesktop(id: Int) = send(message(MSG_REMOVE_DESKTOP, 4) { putInt(id) })

    fun shutdown() {
        running = false
        runCatching { socket?.close() }
        writer.shutdownNow()
    }

    override fun run() {
        while (running) {
            try {
                Socket().use { s ->
                    socket = s
                    s.tcpNoDelay = true
                    s.connect(InetSocketAddress("127.0.0.1", PORT), 1000)
                    output = s.getOutputStream()
                    send(helloMessage(KIND_CONTROL, 0))
                    val refresh = writer.scheduleWithFixedDelay(
                        { write(message(MSG_LIST_DISPLAYS, 0)) }, 0, 2, TimeUnit.SECONDS
                    )
                    try {
                        val input = DataInputStream(BufferedInputStream(s.getInputStream()))
                        while (running) readMessage(input)
                    } finally {
                        refresh.cancel(false)
                    }
                }
            } catch (_: IOException) {
                if (running) listener.onDisconnected()
            } finally {
                output = null
                socket = null
            }
            if (running) SystemClock.sleep(1000)
        }
    }

    private fun readMessage(input: DataInputStream) {
        val type = input.readUnsignedByte()
        val length = input.readInt()
        when (type) {
            MSG_DISPLAY_LIST -> {
                val error = input.readString16()
                val displays = List(input.readUnsignedShort()) {
                    val id = input.readInt()
                    val width = input.readInt()
                    val height = input.readInt()
                    MacDisplay(id, width, height, name = input.readString16(), flags = input.readUnsignedByte())
                }
                listener.onDisplays(displays, error)
            }
            MSG_DESKTOP_ADDED -> listener.onDesktopAdded(input.readInt(), input.readString16())
            else -> input.readFully(ByteArray(length))
        }
    }

    private fun send(bytes: ByteArray) {
        runCatching { writer.execute { write(bytes) } }
    }

    private fun write(bytes: ByteArray) {
        val out = output ?: return
        try {
            synchronized(out) { out.write(bytes) }
        } catch (_: IOException) {
            // The read loop notices and reconnects.
        }
    }
}
