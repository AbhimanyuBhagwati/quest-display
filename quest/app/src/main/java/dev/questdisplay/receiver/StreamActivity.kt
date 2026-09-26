package dev.questdisplay.receiver

import android.app.Activity
import android.app.ActivityManager
import android.content.Context
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView

/**
 * One Quest window showing one Mac display or desktop. Horizon OS gives it the usual window controls, so it
 * can be moved and resized; resizing scales the picture (the stream itself keeps its size).
 */
class StreamActivity : Activity(), SurfaceHolder.Callback, StreamClient.Listener {
    companion object {
        const val EXTRA_KIND = "kind"
        const val EXTRA_TARGET = "target"
        const val EXTRA_TITLE = "title"
    }

    private lateinit var videoView: AspectFitSurfaceView
    private lateinit var statusView: TextView
    private lateinit var endedView: TextView
    private var client: StreamClient? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val title = intent.getStringExtra(EXTRA_TITLE) ?: "Mac"
        setTitle(title)
        @Suppress("DEPRECATION")
        setTaskDescription(ActivityManager.TaskDescription(title))

        videoView = AspectFitSurfaceView(this)
        statusView = TextView(this).apply {
            setTextColor(Color.WHITE)
            setBackgroundColor(0x99000000.toInt())
            textSize = 14f
            setPadding(24, 12, 24, 12)
        }
        endedView = TextView(this).apply {
            setTextColor(Color.WHITE)
            textSize = 20f
            gravity = Gravity.CENTER
            setPadding(48, 48, 48, 48)
            visibility = View.GONE
        }
        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.BLACK)
            addView(videoView, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT, Gravity.CENTER))
            addView(statusView, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.START))
            addView(endedView, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            // Tap anywhere to show/hide the status line.
            setOnClickListener {
                statusView.visibility = if (statusView.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            }
        }
        setContentView(root)
        videoView.holder.addCallback(this)
    }

    override fun onStart() {
        super.onStart()
        QuestAudio.acquire()
    }

    override fun onStop() {
        QuestAudio.release()
        super.onStop()
    }

    override fun surfaceCreated(holder: SurfaceHolder) {
        if (endedView.visibility == View.VISIBLE) return
        val kind = intent.getIntExtra(EXTRA_KIND, KIND_DISPLAY)
        val target = intent.getIntExtra(EXTRA_TARGET, 0)
        client = StreamClient(holder.surface, kind, target, this).also { it.start() }
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {}

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        client?.shutdown()
        client = null
    }

    override fun onStatus(text: String) = runOnUiThread { statusView.text = text }

    override fun onVideoSize(width: Int, height: Int) = runOnUiThread { videoView.setVideoSize(width, height) }

    override fun onEnded(reason: String) = runOnUiThread {
        statusView.visibility = View.GONE
        endedView.text = "$reason\n\nClose this window, or pick another display in Quest Display."
        endedView.visibility = View.VISIBLE
    }
}

/** Letterboxes the video inside the window instead of stretching it. */
class AspectFitSurfaceView(context: Context) : SurfaceView(context) {
    private var videoWidth = 16
    private var videoHeight = 10

    fun setVideoSize(width: Int, height: Int) {
        if (width == videoWidth && height == videoHeight) return
        videoWidth = width
        videoHeight = height
        requestLayout()
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val maxWidth = MeasureSpec.getSize(widthMeasureSpec)
        val maxHeight = MeasureSpec.getSize(heightMeasureSpec)
        var width = maxWidth
        var height = (maxWidth.toLong() * videoHeight / videoWidth).toInt()
        if (height > maxHeight) {
            height = maxHeight
            width = (maxHeight.toLong() * videoWidth / videoHeight).toInt()
        }
        setMeasuredDimension(width, height)
    }
}
