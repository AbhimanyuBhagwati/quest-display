package dev.questdisplay.receiver

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.Surface
import java.util.concurrent.ConcurrentHashMap

/**
 * The theater: an immersive room (dark, one of the pre-rendered rooms, or passthrough) where each Mac display or
 * desktop is a screen you can grab, move, resize and curve. The room itself is native OpenXR (cpp/theater.cpp); this side runs
 * the streams, the picker connection and the menu.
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
    private val settings by lazy { getSharedPreferences("theater", MODE_PRIVATE) }

    /** Movie or Coding mode ([PROFILE_MOVIE] / [PROFILE_CODING]): how the Mac encodes, and how screens look. */
    @Volatile private var profile = PROFILE_CODING

    /** The surroundings when passthrough is off: [THEME_DARK] or one of the pre-rendered rooms. */
    @Volatile private var theme = THEME_DARK

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        profile = settings.getInt(KEY_PROFILE, PROFILE_CODING)
        theme = settings.getInt(KEY_THEME, THEME_DARK)
        // For trying a room straight from a shell: adb shell am start -n …/.TheaterActivity --ei theme 2
        intent?.getIntExtra(KEY_THEME, -1)?.takeIf { it >= 0 }?.let { theme = it }
        handle = nativeCreate()
        applyLook(profile)
        menu.setProfile(profile)
        nativeSetTheme(handle, theme)
    }

    /** The same from a shell while the theater is open (it's single-task): switches rooms without saving the choice. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val theater = handle.takeIf { it != 0L } ?: return
        intent.getIntExtra(KEY_THEME, -1).takeIf { it >= 0 }?.let {
            theme = it
            nativeSetPassthrough(theater, false)
            nativeSetTheme(theater, it)
        }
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

    /** The room around the screens (passthrough off), remembered for next time. */
    override fun setTheme(theme: Int) {
        if (theme != this.theme) {
            this.theme = theme
            settings.edit().putInt(KEY_THEME, theme).apply()
        }
        val theater = handle.takeIf { it != 0L } ?: return
        nativeSetPassthrough(theater, false)
        nativeSetTheme(theater, theme)
    }

    override fun setCurved(on: Boolean) {
        handle.takeIf { it != 0L }?.let { nativeSetCurved(it, on) }
    }

    override fun hideMenu() {
        handle.takeIf { it != 0L }?.let { nativeSetMenuVisible(it, false) }
    }

    /** Movie: vivid colour, no sharpening (it would add edges to film grain). Coding: sharpened text, exact colour. */
    override fun setProfile(profile: Int) {
        if (profile != this.profile) {
            this.profile = profile
            settings.edit().putInt(KEY_PROFILE, profile).apply()
            streams.values.forEach { it.restart(profile) }
        }
        applyLook(profile)
        menu.setProfile(profile)
    }

    private fun applyLook(profile: Int) {
        val theater = handle.takeIf { it != 0L } ?: return
        val movie = profile == PROFILE_MOVIE
        nativeSetVivid(theater, movie)
        nativeSetSharpen(theater, !movie)
        // 120 Hz in both: 24, 30 and 60 fps all divide into it evenly, so every frame is shown for the same time.
        nativeSetRefreshRate(theater, 120f)
    }

    override fun setRefreshRate(hz: Float) {
        handle.takeIf { it != 0L }?.let { nativeSetRefreshRate(it, hz) }
    }

    override fun setVivid(on: Boolean) {
        handle.takeIf { it != 0L }?.let { nativeSetVivid(it, on) }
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
        val client = StreamClient(surface, kind, target, profile = profile, listener = object : StreamClient.Listener {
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
    fun onModes(
        passthrough: Boolean, curved: Boolean, menuExpanded: Boolean, refreshRate: Float, sharpen: Boolean, vivid: Boolean,
        theme: Int,
    ) {
        menu.setModes(passthrough, curved, menuExpanded, refreshRate, sharpen, vivid, theme)
    }

    @Suppress("unused")
    fun onXrExit() = runOnUiThread { finish() }

    private external fun nativeCreate(): Long
    private external fun nativeDestroy(handle: Long)
    private external fun nativeAddScreen(handle: Long, kind: Int, target: Int)
    private external fun nativeCloseScreen(handle: Long, screenId: Int)
    private external fun nativeSetVideoSize(handle: Long, screenId: Int, width: Int, height: Int)
    private external fun nativeSetPassthrough(handle: Long, on: Boolean)
    private external fun nativeSetTheme(handle: Long, theme: Int)
    private external fun nativeSetCurved(handle: Long, on: Boolean)
    private external fun nativeSetMenuVisible(handle: Long, visible: Boolean)
    private external fun nativeArrange(handle: Long)
    private external fun nativeSetRefreshRate(handle: Long, hz: Float)
    private external fun nativeSetSharpen(handle: Long, on: Boolean)
    private external fun nativeSetVivid(handle: Long, on: Boolean)

    private companion object {
        const val KEY_PROFILE = "profile"
        const val KEY_THEME = "theme"

        init {
            System.loadLibrary("questtheater")
        }
    }
}
