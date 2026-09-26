package dev.questdisplay.receiver

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.StateListDrawable
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/**
 * The picker: the Mac's displays plus its virtual desktops. Each pick opens in its own Quest window; desktops
 * can be added and removed here.
 */
class PickerActivity : Activity(), PickerClient.Listener {
    private lateinit var statusView: TextView
    private lateinit var displayList: LinearLayout
    private lateinit var addButton: View
    private var client: PickerClient? = null
    private var shown: List<MacDisplay>? = null
    private val density by lazy { resources.displayMetrics.density }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        statusView = text("Waiting for your Mac… run scripts/run.sh", 14f, GREY)
        displayList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        addButton = card("+  Add desktop", "A new monitor for your Mac, right of the last one", accent = true) {
            client?.addDesktop()
        }

        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(28), dp(28), dp(28), dp(28))
            addView(text("Quest Display", 26f, Color.WHITE, bold = true))
            addView(statusView, spaced(dp(4), dp(20)))
            addView(card("Dark theater", "All your screens in a dark room: grab, move, resize, curve", accent = true) {
                startActivity(
                    Intent(this@PickerActivity, TheaterActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                )
            })
            addView(section("Displays"), spaced(dp(10), 0))
            addView(displayList)
            addView(addButton, spaced(dp(6), 0))
            addView(
                text(
                    "Desktops are extra monitors for your Mac that only exist in the headset. They sit to the " +
                        "right of your main display: move the cursor off its right edge to reach Desktop 2, then " +
                        "Desktop 3. Drag windows onto any of them.\n\n" +
                        "Grab a Quest window's bar to move it; pull a corner to make it bigger or smaller. " +
                        "Removing a desktop moves its windows back to your other screens.",
                    13f, GREY
                ),
                spaced(dp(20), 0)
            )
        }
        setContentView(ScrollView(this).apply {
            setBackgroundColor(BACKGROUND)
            addView(content)
        })
    }

    override fun onStart() {
        super.onStart()
        client = PickerClient(this).also { it.start() }
    }

    override fun onStop() {
        client?.shutdown()
        client = null
        super.onStop()
    }

    override fun onDisplays(displays: List<MacDisplay>, error: String) = runOnUiThread {
        statusView.text = error.ifEmpty { "Connected to your Mac over USB" }
        addButton.visibility = View.VISIBLE
        if (displays == shown) return@runOnUiThread
        shown = displays
        displayList.removeAllViews()
        for (display in displays) {
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = spaced(0, dp(10))
            }
            val subtitle = "${display.width}×${display.height}" + if (display.isDesktop) " · virtual desktop" else ""
            row.addView(
                card(display.name, subtitle) { open(display) }.apply { layoutParams = rowCell(1f) }
            )
            if (display.isDesktop) {
                row.addView(
                    button("Remove") { client?.removeDesktop(display.id) }.apply {
                        layoutParams = rowCell(0f).apply { marginStart = dp(10) }
                    }
                )
            }
            displayList.addView(row)
        }
    }

    override fun onDesktopAdded(id: Int, name: String) = runOnUiThread {
        open(MacDisplay(id, 0, 0, name, DISPLAY_DESKTOP))
    }

    override fun onDisconnected() = runOnUiThread {
        statusView.text = "Waiting for your Mac… run scripts/run.sh"
        displayList.removeAllViews()
        addButton.visibility = View.GONE
        shown = null
    }

    /**
     * Opens a display in its own Quest window. The data URI makes each display its own document task, so
     * picking one that's already open brings that window forward instead of opening a copy.
     */
    private fun open(display: MacDisplay) {
        val intent = Intent(this, StreamActivity::class.java)
            .setData(Uri.parse("questdisplay://display/${display.id}"))
            .putExtra(StreamActivity.EXTRA_KIND, KIND_DISPLAY)
            .putExtra(StreamActivity.EXTRA_TARGET, display.id)
            .putExtra(StreamActivity.EXTRA_TITLE, display.name)
            .addFlags(Intent.FLAG_ACTIVITY_LAUNCH_ADJACENT)
        startActivity(intent)
    }

    private fun card(title: String, subtitle: String, accent: Boolean = false, onClick: () -> Unit): View =
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(14), dp(18), dp(14))
            background = pressable(if (accent) ACCENT else CARD, if (accent) ACCENT_HOVER else CARD_HOVER)
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
            addView(text(title, 17f, Color.WHITE, bold = true).apply { maxLines = 1 })
            addView(text(subtitle, 13f, if (accent) Color.WHITE else GREY).apply { maxLines = 1 })
            layoutParams = spaced(0, dp(10))
        }

    private fun button(label: String, onClick: () -> Unit) = text(label, 15f, Color.WHITE, bold = true).apply {
        gravity = Gravity.CENTER
        setPadding(dp(16), dp(20), dp(16), dp(20))
        background = pressable(CARD, CARD_HOVER)
        isClickable = true
        isFocusable = true
        setOnClickListener { onClick() }
    }

    private fun pressable(color: Int, hover: Int) = StateListDrawable().apply {
        addState(intArrayOf(android.R.attr.state_pressed), rounded(PRESSED))
        addState(intArrayOf(android.R.attr.state_hovered), rounded(hover))
        addState(intArrayOf(), rounded(color))
    }

    private fun section(title: String) = text(title.uppercase(), 12f, GREY, bold = true).apply {
        letterSpacing = 0.08f
        setPadding(0, 0, 0, dp(8))
    }

    private fun text(value: String, size: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = value
        textSize = size
        setTextColor(color)
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    private fun spaced(top: Int, bottom: Int) = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply {
        topMargin = top
        bottomMargin = bottom
    }

    private fun rowCell(weight: Float) =
        LinearLayout.LayoutParams(if (weight > 0) 0 else WRAP_CONTENT, WRAP_CONTENT, weight)

    private fun rounded(color: Int) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = 14 * density
    }

    private fun dp(value: Int) = (value * density).toInt()

    private companion object {
        const val BACKGROUND = 0xFF111216.toInt()
        const val CARD = 0xFF1E2027.toInt()
        const val CARD_HOVER = 0xFF2A2D36.toInt()
        const val PRESSED = 0xFF363A45.toInt()
        const val ACCENT = 0xFF2F5BD3.toInt()
        const val ACCENT_HOVER = 0xFF3A68E0.toInt()
        const val GREY = 0xFF9A9FAD.toInt()
    }
}
