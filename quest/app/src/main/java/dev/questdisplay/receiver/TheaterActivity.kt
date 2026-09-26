package dev.questdisplay.receiver

import android.app.Activity
import android.os.Bundle
import android.view.Surface
import java.util.concurrent.ConcurrentHashMap

/**
 * The dark theater: an immersive room where each Mac display or desktop is a screen you can grab, move, resize
 * and curve. The room itself is native OpenXR (cpp/theater.cpp); this side runs the streams, the picker
 * connection and the menu.
 *
 * Each screen's decoder renders straight into a compositor layer the native side hands us as a [Surface], so
 * the video never takes an extra GPU pass.
 */
class TheaterActivity : Activity(), PickerClient.Listener, TheaterMenu.Actions {
    @Volatile private var handle = 0L
    private val streams = ConcurrentHashMap<Int, StreamClient>()
    private val showing = ConcurrentHashMap<Int, Int>()  // screen id → display id
    private val menu = TheaterMenu(this)
    private var picker: PickerClient? = null
    private var openedInitialScreens = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handle = nativeCreate()
    }

    override fun onStart() {
        super.onStart()
        picker = PickerClient(this).also { it.start() }
        QuestAudio.acquire()
    }

    override fun onStop() {
        QuestAudio.release()
        picker?.shutdown()
        picker = null
        super.onStop()
    }

    override fun onDestroy() {
        val theater = handle
        handle = 0
        if (theater != 0L) nativeDestroy(theater)  // closes every screen (and its stream) first
        menu.close()
        super.onDestroy()
    }

    // PickerClient.Listener

    override fun onDisplays(displays: List<MacDisplay>, error: String) {
        menu.setDisplays(displays, error)
        // On the way in, put the main display and every virtual desktop on screens around you.
        if (!openedInitialScreens && displays.isNotEmpty()) {
            openedInitialScreens = true
            displays.filter { it.isMain || it.isDesktop }.forEach { addScreen(it.id) }
        }
    }

    override fun onDesktopAdded(id: Int, name: String) = addScreen(id)

    override fun onDisconnected() {
        menu.setDisconnected()
    }

    // TheaterMenu.Actions (menu thread)

    override fun addScreen(displayId: Int) {
        handle.takeIf { it != 0L }?.let { nativeAddScreen(it, KIND_DISPLAY, displayId) }
    }

    override fun addDesktop() {
        picker?.addDesktop()
    }

    override fun removeDesktop(displayId: Int) {
        picker?.removeDesktop(displayId)
    }

    override fun setPassthrough(on: Boolean) {
        handle.takeIf { it != 0L }?.let { nativeSetPassthrough(it, on) }
    }

    override fun setCurved(on: Boolean) {
        handle.takeIf { it != 0L }?.let { nativeSetCurved(it, on) }
    }

    override fun hideMenu() {
        handle.takeIf { it != 0L }?.let { nativeSetMenuVisible(it, false) }
    }

    override fun setRefreshRate(hz: Float) {
        handle.takeIf { it != 0L }?.let { nativeSetRefreshRate(it, hz) }
    }

    override fun setSharpen(on: Boolean) {
        handle.takeIf { it != 0L }?.let { nativeSetSharpen(it, on) }
    }

    override fun arrange() {
        handle.takeIf { it != 0L }?.let { nativeArrange(it) }
    }

    override fun expandMenu() {
        handle.takeIf { it != 0L }?.let { nativeSetMenuVisible(it, true) }
    }

    override fun leave() = runOnUiThread { finish() }

    // Called by the native side, on its XR thread.

    @Suppress("unused")
    fun onScreenSurface(screenId: Int, kind: Int, target: Int, surface: Surface) {
        val client = StreamClient(surface, kind, target, object : StreamClient.Listener {
            override fun onStatus(text: String) {}

            override fun onVideoSize(width: Int, height: Int) {
                handle.takeIf { it != 0L }?.let { nativeSetVideoSize(it, screenId, width, height) }
            }

            override fun onEnded(reason: String) {
                handle.takeIf { it != 0L }?.let { nativeCloseScreen(it, screenId) }
            }
        })
        streams[screenId] = client
        showing[screenId] = target
        menu.setShowing(showing.values.toSet())
        client.start()
    }

    /** The decoder must let go of the surface before the native side destroys it, so this blocks until it has. */
    @Suppress("unused")
    fun onScreenClosed(screenId: Int) {
        streams.remove(screenId)?.shutdown()
        showing.remove(screenId)
        menu.setShowing(showing.values.toSet())
    }

    @Suppress("unused")
    fun onPanelSurface(surface: Surface, width: Int, height: Int) {
        menu.attach(surface, width, height)
    }

    @Suppress("unused")
    fun onPanelPointer(x: Float, y: Float, click: Boolean) {
        menu.pointer(x, y, click)
    }

    @Suppress("unused")
    fun onModes(passthrough: Boolean, curved: Boolean, menuExpanded: Boolean, refreshRate: Float, sharpen: Boolean) {
        menu.setModes(passthrough, curved, menuExpanded, refreshRate, sharpen)
    }

    @Suppress("unused")
    fun onXrExit() = runOnUiThread { finish() }

    private external fun nativeCreate(): Long
    private external fun nativeDestroy(handle: Long)
    private external fun nativeAddScreen(handle: Long, kind: Int, target: Int)
    private external fun nativeCloseScreen(handle: Long, screenId: Int)
    private external fun nativeSetVideoSize(handle: Long, screenId: Int, width: Int, height: Int)
    private external fun nativeSetPassthrough(handle: Long, on: Boolean)
    private external fun nativeSetCurved(handle: Long, on: Boolean)
    private external fun nativeSetMenuVisible(handle: Long, visible: Boolean)
    private external fun nativeArrange(handle: Long)
    private external fun nativeSetRefreshRate(handle: Long, hz: Float)
    private external fun nativeSetSharpen(handle: Long, on: Boolean)

    private companion object {
        init {
            System.loadLibrary("questtheater")
        }
    }
}
