package com.hongzhou.offlinecaption

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.util.DisplayMetrics
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import java.util.ArrayDeque
import kotlin.math.hypot

data class CaptionSettings(
    val fontSize: Int = 36,
    val theme: String = "high_contrast",
    val maxLines: Int = 5,
    val expanded: Boolean = true,
)

/**
 * 桌面悬浮字幕窗：可拖动的胶囊/大字卡双形态，按钮极少，面向长辈使用。
 * 仅显示识别文字，不重复显示逐句时间戳（时间戳只保存在 txt 中）。
 */
class FloatingCaptionView(
    private val context: Context,
    private val settings: CaptionSettings,
    private val callbacks: Callbacks,
) {
    interface Callbacks {
        fun onTogglePause()
        fun onStop()
        fun onOpenSettings()
        fun onExpandedChanged(expanded: Boolean)
    }

    private data class Palette(
        val bg: Int,
        val bar: Int,
        val text: Int,
        val accent: Int,
        val border: Int,
        val buttonText: Int,
        val buttonBg: Int,
    )

    private val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val density = context.resources.displayMetrics.density
    private val screenWidth: Int
    private val screenHeight: Int

    private val params = WindowManager.LayoutParams(
        WindowManager.LayoutParams.WRAP_CONTENT,
        WindowManager.LayoutParams.WRAP_CONTENT,
        WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
        WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
            WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
        PixelFormat.TRANSLUCENT
    ).apply {
        gravity = Gravity.TOP or Gravity.START
        x = dp(16)
        y = dp(110)
    }

    private val segments = ArrayDeque<String>()
    private var expanded = settings.expanded
    private var paused = false
    private var statusText = "正在听 · 切换应用也会继续"
    private var statusOk = true
    private var attached = false

    private var root: DraggableContainer? = null
    private var capsuleText: TextView? = null
    private var linesText: TextView? = null
    private var statusView: TextView? = null
    private var expandButton: TextView? = null
    private var pauseButton: TextView? = null

    init {
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        wm.defaultDisplay.getMetrics(metrics)
        screenWidth = metrics.widthPixels
        screenHeight = metrics.heightPixels
    }

    fun isShown(): Boolean = attached

    @SuppressLint("InflateParams")
    fun show() {
        if (attached) return
        root = buildView()
        try {
            wm.addView(root, params)
            attached = true
        } catch (t: Throwable) {
            root = null
            throw t
        }
    }

    fun hide() {
        if (!attached) return
        try {
            wm.removeView(root)
        } catch (_: Throwable) {
        }
        root = null
        attached = false
    }

    fun pushSegment(text: String) {
        segments.addLast(text)
        val max = settings.maxLines.coerceIn(1, 8)
        while (segments.size > max) segments.removeFirst()
        render()
    }

    fun setStatus(text: String, ok: Boolean) {
        statusText = text
        statusOk = ok
        statusView?.text = if (ok) "● $text" else "○ $text"
        statusView?.setTextColor(if (ok) palette().accent else palette().buttonText)
    }

    fun setPaused(value: Boolean) {
        paused = value
        pauseButton?.text = if (value) "继续" else "暂停"
        render()
    }

    private fun palette(): Palette {
        return when (settings.theme) {
            "dark" -> Palette(
                bg = Color.parseColor("#0b1220"),
                bar = Color.parseColor("#1f2937"),
                text = Color.parseColor("#f8fafc"),
                accent = Color.parseColor("#22c55e"),
                border = Color.parseColor("#334155"),
                buttonText = Color.parseColor("#e2e8f0"),
                buttonBg = Color.parseColor("#334155"),
            )
            "warm" -> Palette(
                bg = Color.parseColor("#fdf6e3"),
                bar = Color.parseColor("#f5e6c8"),
                text = Color.parseColor("#1f2937"),
                accent = Color.parseColor("#b45309"),
                border = Color.parseColor("#d6c39b"),
                buttonText = Color.parseColor("#1f2937"),
                buttonBg = Color.parseColor("#ead9b4"),
            )
            else -> Palette(
                bg = Color.parseColor("#000000"),
                bar = Color.parseColor("#111111"),
                text = Color.parseColor("#ffffff"),
                accent = Color.parseColor("#ffe500"),
                border = Color.parseColor("#ffffff"),
                buttonText = Color.parseColor("#ffffff"),
                buttonBg = Color.parseColor("#262626"),
            )
        }
    }

    private fun dp(value: Int): Int = (value * density).toInt()

    private fun buildView(): DraggableContainer {
        val p = palette()
        val container = DraggableContainer(context, wm, params).apply {
            orientation = LinearLayout.VERTICAL
            background = rounded(p.bg, p.border, dp(2))
            layoutParams = LinearLayout.LayoutParams(
                minOf(screenWidth - dp(24), dp(760)),
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }

        statusView = TextView(context).apply {
            text = if (statusOk) "● $statusText" else "○ $statusText"
            textSize = 13f
            setTextColor(if (statusOk) p.accent else p.buttonText)
            setPadding(dp(14), dp(8), dp(14), dp(4))
        }
        container.addView(statusView)

        capsuleText = TextView(context).apply {
            text = segments.lastOrNull() ?: "正在听…"
            textSize = (settings.fontSize * 0.62f).coerceIn(18f, 30f)
            setTextColor(p.text)
            setTypeface(typeface, Typeface.BOLD)
            maxLines = 2
            setPadding(dp(14), dp(2), dp(12), dp(10))
            visibility = if (expanded) View.GONE else View.VISIBLE
        }
        container.addView(capsuleText)

        linesText = TextView(context).apply {
            text = linesValue()
            textSize = settings.fontSize.coerceIn(20, 64).toFloat()
            setTextColor(p.text)
            setLineSpacing(dp(6).toFloat(), 1f)
            setPadding(dp(14), dp(6), dp(14), dp(12))
            maxLines = 12
            isScrollContainer = true
            visibility = if (expanded) View.VISIBLE else View.GONE
        }
        container.addView(linesText)

        val bar = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(p.bar)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }

        expandButton = pillButton(if (expanded) "收起" else "展开", p) {
            expanded = !expanded
            callbacks.onExpandedChanged(expanded)
            render()
        }
        pauseButton = pillButton(if (paused) "继续" else "暂停", p) {
            callbacks.onTogglePause()
        }
        val stopButton = pillButton("停止", p) { callbacks.onStop() }
        val settingButton = pillButton("设置", p) { callbacks.onOpenSettings() }

        for (button in listOf(expandButton, pauseButton, stopButton, settingButton)) {
            bar.addView(
                button,
                LinearLayout.LayoutParams(0, dp(44), 1f).apply { marginEnd = dp(6) }
            )
        }
        (bar.getChildAt(bar.childCount - 1)?.layoutParams as? LinearLayout.LayoutParams)
            ?.marginEnd = 0
        container.addView(bar)

        return container
    }

    private fun pillButton(label: String, p: Palette, onClick: () -> Unit): TextView {
        return TextView(context).apply {
            text = label
            textSize = 15f
            gravity = Gravity.CENTER
            setTextColor(p.buttonText)
            background = rounded(p.buttonBg, null, dp(10))
            setPadding(dp(6), dp(8), dp(6), dp(8))
            setOnClickListener { onClick() }
        }
    }

    private fun rounded(fill: Int, stroke: Int?, radius: Int): GradientDrawable {
        return GradientDrawable().apply {
            setColor(fill)
            cornerRadius = radius.toFloat()
            if (stroke != null) setStroke(1, stroke)
        }
    }

    private fun linesValue(): String {
        return if (segments.isEmpty()) "对着麦克风说话，这里会显示大字字幕。"
        else segments.joinToString("\n")
    }

    private fun render() {
        capsuleText?.text = segments.lastOrNull() ?: "正在听…"
        linesText?.text = linesValue()
        capsuleText?.visibility = if (expanded) View.GONE else View.VISIBLE
        linesText?.visibility = if (expanded) View.VISIBLE else View.GONE
        expandButton?.text = if (expanded) "收起" else "展开"
        pauseButton?.text = if (paused) "继续" else "暂停"
        root?.layoutParams = LinearLayout.LayoutParams(
            if (expanded) screenWidth - dp(24) else minOf(screenWidth - dp(24), dp(760)),
            LinearLayout.LayoutParams.WRAP_CONTENT
        )
        root?.let { wm.updateViewLayout(it, params) }
    }

    /** 允许在悬浮窗任意非按钮区域拖动，点击不触发拖动。 */
    private class DraggableContainer(
        context: Context,
        private val wm: WindowManager,
        private val params: WindowManager.LayoutParams,
    ) : LinearLayout(context) {
        private var downX = 0f
        private var downY = 0f
        private var startX = 0
        private var startY = 0
        private var dragging = false

        override fun onInterceptTouchEvent(ev: MotionEvent): Boolean {
            when (ev.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = ev.rawX
                    downY = ev.rawY
                    startX = params.x
                    startY = params.y
                    dragging = false
                }
                MotionEvent.ACTION_MOVE -> {
                    if (!dragging && hypot((ev.rawX - downX).toDouble(), (ev.rawY - downY).toDouble()) > dp(8)) {
                        dragging = true
                    }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> dragging = false
            }
            return dragging
        }

        @SuppressLint("ClickableViewAccessibility")
        override fun onTouchEvent(ev: MotionEvent): Boolean {
            when (ev.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = ev.rawX
                    downY = ev.rawY
                    startX = params.x
                    startY = params.y
                    return true
                }
                MotionEvent.ACTION_MOVE -> {
                    params.x = startX + (ev.rawX - downX).toInt()
                    params.y = startY + (ev.rawY - downY).toInt()
                    wm.updateViewLayout(this, params)
                    return true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> dragging = false
            }
            return super.onTouchEvent(ev)
        }

        private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    }
}
