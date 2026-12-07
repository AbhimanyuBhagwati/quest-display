package dev.questdisplay.receiver

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.RectF
import android.graphics.Typeface
import android.os.Handler
import android.os.HandlerThread
import android.view.Surface

/**
 * Surroundings when passthrough is off: a dark room with a faint floor grid, or one of the pre-rendered rooms
 * (quest/environments): a movie theater, a black room under a starlit ceiling, an old library, a great hall with
 * floating candles.
 */
const val THEME_DARK = 0
const val THEME_CINEMA = 1
const val THEME_STARRY = 2
const val THEME_LIBRARY = 3
const val THEME_HALL = 4

/**
 * The theater's floating menu. The native side gives us a Surface that the compositor shows as a panel in the
 * room; we draw it with a Canvas and get pointer events (in panel pixels) from the controller rays.
 */
class TheaterMenu(private val actions: Actions) {
    interface Actions {
        fun addScreen(displayId: Int)
        fun addDesktop()
        fun removeDesktop(displayId: Int)
        fun setPassthrough(on: Boolean)
        fun setTheme(theme: Int)
        fun setCurved(on: Boolean)
        fun hideMenu()
        fun expandMenu()
        fun arrange()
        fun setRefreshRate(hz: Float)
        fun setSharpen(on: Boolean)
        fun setVivid(on: Boolean)
        fun setProfile(profile: Int)
        fun leave()
    }

    private class Button(val rect: RectF, val action: () -> Unit)

    private val thread = HandlerThread("theater-menu").apply { start() }
    private val handler = Handler(thread.looper)

    // Only touched on `thread`.
    private var surface: Surface? = null
    private var width = 0
    private var height = 0
    private var displays: List<MacDisplay> = emptyList()
    private var showing: Set<Int> = emptySet()
    private var status = WAITING
    private var passthrough = false
    private var theme = THEME_DARK
    private var curved = false
    private var expanded = true
    private var refreshRate = 0f
    private var sharpen = false
    private var vivid = false
    private var profile = PROFILE_CODING
    private var pointerX = -1f
    private var pointerY = -1f
    private var buttons = listOf<Button>()

    fun attach(surface: Surface, width: Int, height: Int) = handler.post {
        this.surface = surface
        this.width = width
        this.height = height
        draw()
    }

    fun setDisplays(list: List<MacDisplay>, error: String) = handler.post {
        val newStatus = error.ifEmpty { "Connected to your Mac over USB" }
        if (list == displays && newStatus == status) return@post
        displays = list
        status = newStatus
        draw()
    }

    fun setDisconnected() = handler.post {
        displays = emptyList()
        status = WAITING
        draw()
    }

    fun setShowing(displayIds: Set<Int>) = handler.post {
        showing = displayIds
        draw()
    }

    fun setModes(
        passthrough: Boolean, curved: Boolean, expanded: Boolean, refreshRate: Float, sharpen: Boolean, vivid: Boolean,
        theme: Int,
    ) =
        handler.post {
            this.vivid = vivid
            this.theme = theme
            this.passthrough = passthrough
            this.curved = curved
            this.expanded = expanded
            this.refreshRate = refreshRate
            this.sharpen = sharpen
            draw()
        }

    fun setProfile(profile: Int) = handler.post {
        this.profile = profile
        draw()
    }

    /** x/y in panel pixels; negative when the ray left the panel. */
    fun pointer(x: Float, y: Float, click: Boolean) = handler.post {
        val before = buttonAt(pointerX, pointerY)
        pointerX = x
        pointerY = y
        if (click) buttonAt(x, y)?.action?.invoke()
        if (click || buttonAt(x, y) !== before) draw()
    }

    fun close() = handler.post {
        surface = null
        thread.quitSafely()
    }

    private fun buttonAt(x: Float, y: Float) = buttons.firstOrNull { it.rect.contains(x, y) }

    private fun draw() {
        val surface = surface ?: return
        val canvas = try {
            surface.lockHardwareCanvas()
        } catch (_: Exception) {
            return  // the surface went away with the theater
        }
        try {
            paint(canvas)
        } finally {
            surface.unlockCanvasAndPost(canvas)
        }
    }

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Typeface.DEFAULT }
    private val bold = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Typeface.DEFAULT_BOLD }

    private fun paint(canvas: Canvas) {
        canvas.drawColor(Color.TRANSPARENT, PorterDuff.Mode.CLEAR)
        if (!expanded) return paintTab(canvas)
        val newButtons = mutableListOf<Button>()
        val pad = 48f

        fill.color = BACKGROUND
        canvas.drawRoundRect(RectF(0f, 0f, width.toFloat(), height.toFloat()), 44f, 44f, fill)

        write(canvas, "Quest Display · Theater", pad, 88f, 46f, Color.WHITE, bold)
        write(canvas, status, pad, 134f, 26f, GREY, text)

        // Top right: Movie or Coding mode — how the Mac encodes every screen, and how the screens look.
        fun mode(label: String, caption: String, value: Int, right: Float) {
            val rect = RectF(right - 220f, 34f, right, 146f)
            val on = profile == value
            button(canvas, rect, "", if (on) ACCENT else CARD)
            bold.textSize = 34f
            bold.color = Color.WHITE
            canvas.drawText(label, rect.centerX() - bold.measureText(label) / 2, rect.top + 54f, bold)
            text.textSize = 21f
            text.color = if (on) Color.WHITE else GREY
            canvas.drawText(caption, rect.centerX() - text.measureText(caption) / 2, rect.top + 88f, text)
            newButtons += Button(rect) { actions.setProfile(value) }
        }
        mode("Coding", "sharpest text", PROFILE_CODING, width - pad)
        mode("Movie", "vivid · 120 fps", PROFILE_MOVIE, width - pad - 232f)

        // Surroundings.
        var x = pad
        val rowTop = 170f
        fun toggle(label: String, on: Boolean, action: () -> Unit) {
            val w = bold.apply { textSize = 26f }.measureText(label) + 44f
            val rect = RectF(x, rowTop, x + w, rowTop + 72f)
            button(canvas, rect, label, if (on) ACCENT else CARD, center = true, size = 26f)
            newButtons += Button(rect, action)
            x += w + 10f
        }
        fun room(label: String, value: Int) = toggle(label, !passthrough && theme == value) { actions.setTheme(value) }
        room("Dark room", THEME_DARK)
        room("Starry", THEME_STARRY)
        room("Library", THEME_LIBRARY)
        room("Great hall", THEME_HALL)
        room("Cinema", THEME_CINEMA)
        toggle("Passthrough", passthrough) { actions.setPassthrough(true) }

        // Fine-tuning (the modes set most of these): refresh rate, screen shape, text filtering, colour.
        var left = pad
        val tuneTop = 262f
        fun small(label: String, on: Boolean, w: Float, action: () -> Unit) {
            val rect = RectF(left, tuneTop, left + w, tuneTop + 50f)
            button(canvas, rect, label, if (on) ACCENT else CARD, center = true, size = 23f)
            newButtons += Button(rect, action)
            left += w + 8f
        }
        if (refreshRate > 0) {
            for (hz in listOf(72f, 90f, 120f)) {
                small("${hz.toInt()} Hz", kotlin.math.abs(hz - refreshRate) < 1, 104f) { actions.setRefreshRate(hz) }
            }
            left += 28f
        }
        small("Flat", !curved, 104f) { actions.setCurved(false) }
        small("Curved", curved, 104f) { actions.setCurved(true) }
        left += 28f
        small("Smooth text", !sharpen, 150f) { actions.setSharpen(false) }
        small("Crisp text", sharpen, 150f) { actions.setSharpen(true) }
        small("Vivid colour", vivid, 150f) { actions.setVivid(!vivid) }

        // Displays and desktops: click to put one on a screen in the room.
        val listTop = 334f
        write(canvas, "SCREENS", pad, listTop + 34f, 22f, GREY, bold)
        val hide = RectF(width - pad - 170f, listTop, width - pad, listTop + 50f)
        button(canvas, hide, "Minimize", CARD, center = true, size = 23f)
        newButtons += Button(hide) { actions.hideMenu() }
        val arrange = RectF(hide.left - 8f - 150f, listTop, hide.left - 8f, listTop + 50f)
        button(canvas, arrange, "Arrange", CARD, center = true, size = 23f)
        newButtons += Button(arrange) { actions.arrange() }
        var y = listTop + 64f
        val rowHeight = 78f
        val maxRows = 4
        for (display in displays.take(maxRows)) {
            val removeWidth = if (display.isDesktop) 150f else 0f
            val rect = RectF(pad, y, width - pad - (if (removeWidth > 0) removeWidth + 12f else 0f), y + rowHeight)
            val on = display.id in showing
            button(canvas, rect, "", if (on) CARD_ON else CARD)
            write(canvas, display.name, rect.left + 28f, rect.top + 37f, 29f, Color.WHITE, bold)
            val detail = "${display.width}×${display.height}" +
                (if (display.isDesktop) " · virtual desktop" else "") + if (on) " · on a screen" else " · click to show"
            write(canvas, detail, rect.left + 28f, rect.top + 66f, 22f, GREY, text)
            newButtons += Button(rect) { actions.addScreen(display.id) }
            if (display.isDesktop) {
                val remove = RectF(rect.right + 12f, y, width - pad, y + rowHeight)
                button(canvas, remove, "Remove", CARD, center = true)
                newButtons += Button(remove) { actions.removeDesktop(display.id) }
            }
            y += rowHeight + 10f
        }
        if (displays.size > maxRows) {
            write(canvas, "+ ${displays.size - maxRows} more (use the picker window)", pad, y + 26f, 22f, GREY, text)
            y += 40f
        }
        if (status != WAITING) {
            val add = RectF(pad, y, pad + 300f, y + 64f)
            button(canvas, add, "+  Add desktop", ACCENT, center = true)
            newButtons += Button(add) { actions.addDesktop() }
        }

        // Footer.
        val footerY = height - 44f
        write(
            canvas,
            "Drag a screen or its bar to move · drag a corner to resize · B/Y closes the one you point at",
            pad, footerY, 21f, GREY, text
        )
        val leave = RectF(width - pad - 150f, footerY - 42f, width - pad, footerY + 14f)
        button(canvas, leave, "Leave", CARD, center = true)
        newButtons += Button(leave) { actions.leave() }

        buttons = newButtons
    }

    /** Minimized: the whole surface becomes a small "Menu" tab (the compositor shows it small); click to reopen. */
    private fun paintTab(canvas: Canvas) {
        val rect = RectF(0f, 0f, width.toFloat(), height.toFloat())
        fill.color = if (rect.contains(pointerX, pointerY)) lighten(BACKGROUND) else BACKGROUND
        canvas.drawRoundRect(rect, 200f, 200f, fill)
        bold.textSize = 300f
        bold.color = Color.WHITE
        val label = "Menu"
        canvas.drawText(label, rect.centerX() - bold.measureText(label) / 2, rect.centerY() + 105f, bold)
        buttons = listOf(Button(rect) { actions.expandMenu() })
    }

    private fun button(
        canvas: Canvas, rect: RectF, label: String, color: Int, center: Boolean = false, size: Float = 28f,
    ) {
        val hovered = rect.contains(pointerX, pointerY)
        fill.color = if (hovered) lighten(color) else color
        canvas.drawRoundRect(rect, 20f, 20f, fill)
        if (label.isNotEmpty()) {
            bold.textSize = size
            bold.color = Color.WHITE
            val tx = if (center) rect.centerX() - bold.measureText(label) / 2 else rect.left + 28f
            canvas.drawText(label, tx, rect.centerY() + size * 0.36f, bold)
        }
    }

    private fun write(canvas: Canvas, value: String, x: Float, y: Float, size: Float, color: Int, paint: Paint) {
        paint.textSize = size
        paint.color = color
        canvas.drawText(value, x, y, paint)
    }

    private fun lighten(color: Int) = Color.argb(
        Color.alpha(color),
        (Color.red(color) + 24).coerceAtMost(255),
        (Color.green(color) + 24).coerceAtMost(255),
        (Color.blue(color) + 28).coerceAtMost(255),
    )

    private companion object {
        const val WAITING = "Waiting for your Mac… run scripts/run.sh"
        const val BACKGROUND = 0xF2141519.toInt()
        const val CARD = 0xFF23252D.toInt()
        const val CARD_ON = 0xFF1F3A2E.toInt()
        const val ACCENT = 0xFF2F5BD3.toInt()
        const val GREY = 0xFF9A9FAD.toInt()
    }
}
