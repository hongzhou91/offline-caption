package com.hongzhou.offlinecaption

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.text.method.ScrollingMovementMethod
import android.util.Log
import android.view.View
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineSenseVoiceModelConfig
import com.k2fsa.sherpa.onnx.SileroVadModelConfig
import com.k2fsa.sherpa.onnx.Vad
import com.k2fsa.sherpa.onnx.VadModelConfig
import com.k2fsa.sherpa.onnx.WaveReader
import kotlin.concurrent.thread

/**
 * 设置与查看入口。录音、识别与悬浮窗由 CaptionService 承载，
 * 因此切到微信/桌面/锁屏后字幕不会停止。
 */
class MainActivity : Activity() {
    companion object {
        private const val TAG = "OfflineCaption"
        private const val REQUEST_RECORD_AUDIO = 200
        private const val REQUEST_NOTIFICATIONS = 201
        private const val REQUEST_OVERLAY = 202
        private const val SAMPLE_RATE = 16000
        private const val BLOCK_SIZE = 512
        private const val PREFS_NAME = "caption_prefs"
        private val BG = Color.parseColor("#0b1220")
        private val TEXT = Color.parseColor("#f8fafc")
        private val MUTED = Color.parseColor("#94a3b8")
        private val ACCENT = Color.parseColor("#22c55e")
        private val ACCENT_DARK = Color.parseColor("#052e16")
        private val DANGER = Color.parseColor("#ef4444")
        private val WARNING = Color.parseColor("#f59e0b")
        private val CARD = Color.parseColor("#1f2937")
    }

    private lateinit var statusText: TextView
    private lateinit var transcriptView: TextView
    private lateinit var fileText: TextView
    private lateinit var scrollView: ScrollView
    private lateinit var startButton: Button
    private lateinit var stopButton: Button
    private lateinit var clearButton: Button
    private lateinit var shareButton: Button

    private val mainHandler = Handler(Looper.getMainLooper())
    private val lastTranscript = StringBuilder()
    private var serviceRunning = false
    private var receiverRegistered = false

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                CaptionService.EVENT_STATUS -> {
                    val ok = intent.getBooleanExtra(CaptionService.EXTRA_OK, true)
                    statusText.text = intent.getStringExtra(CaptionService.EXTRA_TEXT) ?: "正在听"
                    statusText.setTextColor(if (ok) ACCENT else WARNING)
                }
                CaptionService.EVENT_SEGMENT -> {
                    val line = intent.getStringExtra(CaptionService.EXTRA_TEXT) ?: return
                    val stamped = intent.getStringExtra(CaptionService.EXTRA_STAMPED) ?: "$line\n"
                    if (lastTranscript.isEmpty()) {
                        transcriptView.text = ""
                    }
                    lastTranscript.append(stamped)
                    transcriptView.append(if (transcriptView.text.isEmpty()) line else "\n$line")
                    scrollView.post { scrollView.fullScroll(View.FOCUS_DOWN) }
                    updateButtons()
                }
                CaptionService.EVENT_STOPPED -> {
                    serviceRunning = false
                    statusText.text = "已停止 · 字幕已保存到 txt"
                    statusText.setTextColor(ACCENT)
                    fileText.text = "保存：下载/离线字幕/（每次开始新建文件）"
                    updateButtons()
                }
                CaptionService.EVENT_ERROR -> {
                    val msg = intent.getStringExtra(CaptionService.EXTRA_TEXT) ?: "出错了"
                    statusText.text = msg
                    statusText.setTextColor(DANGER)
                    toast(msg)
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = BG
        window.navigationBarColor = BG
        buildUi()

        if (!getSharedPreferences(PREFS_NAME, MODE_PRIVATE).getBoolean("guided", false)) {
            showGuide()
        }
        if (intent.getBooleanExtra("open_settings", false)) {
            showSettings()
        }
        if (intent.getBooleanExtra("self_test", false)) {
            runSelfTest()
        }
    }

    override fun onStart() {
        super.onStart()
        val filter = IntentFilter().apply {
            addAction(CaptionService.EVENT_STATUS)
            addAction(CaptionService.EVENT_SEGMENT)
            addAction(CaptionService.EVENT_STOPPED)
            addAction(CaptionService.EVENT_ERROR)
        }
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            registerReceiver(receiver, filter)
        }
        receiverRegistered = true
    }

    override fun onStop() {
        if (receiverRegistered) {
            unregisterReceiver(receiver)
            receiverRegistered = false
        }
        super.onStop()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra("open_settings", false)) showSettings()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(BG)
            setPadding(dp(20), dp(18), dp(20), dp(14))
            fitsSystemWindows = true
        }

        root.addView(TextView(this).apply {
            text = "离线字幕 · 悬浮版"
            textSize = 28f
            setTextColor(TEXT)
            setTypeface(typeface, Typeface.BOLD)
        })
        root.addView(TextView(this).apply {
            text = "本机离线 · 切到微信/桌面也能悬浮看字 · 不上传"
            textSize = 12f
            setTextColor(MUTED)
        })

        statusText = TextView(this).apply {
            text = "点「开始悬浮字幕」，然后切到任意应用试试"
            textSize = 13f
            setTextColor(WARNING)
            setPadding(0, dp(8), 0, dp(8))
        }
        root.addView(statusText)

        startButton = makeButton("开始悬浮字幕", ACCENT, ACCENT_DARK)
        stopButton = makeButton("停止", CARD, TEXT)
        clearButton = makeButton("清空显示", CARD, TEXT)
        shareButton = makeButton("设置 / 说明", CARD, TEXT)

        root.addView(buttonRow(startButton, stopButton))
        root.addView(buttonRow(clearButton, shareButton))

        startButton.setOnClickListener { requestAndStart() }
        stopButton.setOnClickListener { stopService() }
        clearButton.setOnClickListener { clearDisplay() }
        shareButton.setOnClickListener { showSettings() }
        updateButtons()

        scrollView = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#070d18"))
            isFillViewport = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                0,
                1f
            ).apply {
                topMargin = dp(10)
                bottomMargin = dp(8)
            }
        }
        transcriptView = TextView(this).apply {
            text = "这里同步显示识别文字。\n\n点「开始悬浮字幕」后，可以切到微信、浏览器或桌面，" +
                "字幕会浮在最上层；按住字幕可拖动位置，点「收起」变成细长条。\n\n" +
                "建议：面对面 1~2 米；语音消息、电话需开外放才能听见。"
            textSize = 22f
            setTextColor(TEXT)
            setLineSpacing(dp(6).toFloat(), 1f)
            setPadding(dp(14), dp(14), dp(14), dp(14))
            setTextIsSelectable(true)
            movementMethod = ScrollingMovementMethod()
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT
            )
        }
        scrollView.addView(transcriptView)
        root.addView(scrollView)

        fileText = TextView(this).apply {
            text = "保存：下载/离线字幕/（每次开始新建 txt）"
            textSize = 11f
            setTextColor(MUTED)
            setPadding(0, dp(2), 0, dp(4))
        }
        root.addView(fileText)

        root.addView(TextView(this).apply {
            text = "模型：SenseVoice / FunAudioLLM（FunASR 许可）· 本工具不是医疗器械 · 点击查看说明"
            textSize = 11f
            setTextColor(MUTED)
            setPadding(0, 0, 0, dp(4))
            setOnClickListener { showCredits() }
        })

        setContentView(root)
    }

    private fun makeButton(label: String, bgColor: Int, fgColor: Int): Button {
        return Button(this).apply {
            text = label
            textSize = 16f
            isAllCaps = false
            setTextColor(fgColor)
            background = GradientDrawable().apply {
                setColor(bgColor)
                cornerRadius = dp(14).toFloat()
            }
            setPadding(dp(8), dp(10), dp(8), dp(10))
            minimumHeight = 0
            minHeight = 0
        }
    }

    private fun buttonRow(left: Button, right: Button): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(6) }
            addView(
                left,
                LinearLayout.LayoutParams(0, dp(56), 1f).apply { marginEnd = dp(8) }
            )
            addView(right, LinearLayout.LayoutParams(0, dp(56), 1f))
        }
    }

    private fun updateButtons() {
        startButton.isEnabled = !serviceRunning
        stopButton.isEnabled = serviceRunning
        clearButton.isEnabled = lastTranscript.isNotEmpty() && !serviceRunning
    }

    // ------------------------------------------------------------- permissions
    private fun requestAndStart() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
            return
        }
        if (!Settings.canDrawOverlays(this)) {
            AlertDialog.Builder(this)
                .setTitle("需要开启悬浮窗权限")
                .setMessage(
                    "要让字幕浮在微信、桌面等界面上方，需要允许「显示在其他应用上层」：\n\n" +
                        "1. 点下方「去开启」\n" +
                        "2. 找到「离线字幕」并打开开关\n" +
                        "3. 返回后即可开始\n\n" +
                        "若找不到开关，可在系统设置搜「悬浮窗」或「显示在其他应用上层」。"
                )
                .setPositiveButton("去开启") { _, _ ->
                    try {
                        @Suppress("DEPRECATION")
                        startActivityForResult(
                            Intent(
                                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                                Uri.parse("package:$packageName")
                            ),
                            REQUEST_OVERLAY
                        )
                    } catch (_: Throwable) {
                        toast("请到系统设置 → 应用 → 离线字幕 → 显示在其他应用上层 手动开启")
                    }
                }
                .setNegativeButton("取消", null)
                .show()
            return
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQUEST_NOTIFICATIONS)
            return
        }
        if (Build.VERSION.SDK_INT >= 29) {
            val power = getSystemService(Context.POWER_SERVICE) as? PowerManager
            if (power != null && !power.isIgnoringBatteryOptimizations(packageName)) {
                AlertDialog.Builder(this)
                    .setTitle("建议关闭电池优化")
                    .setMessage(
                        "国产手机省电策略可能在锁屏后冻结后台录音。建议把「离线字幕」加入电池优化白名单；" +
                            "也可以先跳过，实测有问题再设置。"
                    )
                    .setPositiveButton("去设置") { _, _ ->
                        try {
                            startActivity(
                                Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                                    data = Uri.parse("package:$packageName")
                                }
                            )
                        } catch (_: Throwable) {
                            toast("请到系统设置 → 电池 → 电池优化，把离线字幕设为「不允许优化」")
                        }
                        launchService()
                    }
                    .setNegativeButton("先跳过") { _, _ -> launchService() }
                    .show()
                return
            }
        }
        launchService()
    }

    private fun launchService() {
        serviceRunning = true
        statusText.text = "正在启动离线模型和悬浮窗…"
        statusText.setTextColor(WARNING)
        updateButtons()
        val intent = Intent(this, CaptionService::class.java).apply {
            action = CaptionService.ACTION_START
        }
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(intent)
        else startService(intent)
    }

    private fun stopService() {
        val intent = Intent(this, CaptionService::class.java).apply {
            action = CaptionService.ACTION_STOP
        }
        startService(intent)
        serviceRunning = false
        statusText.text = "正在结束本次字幕…"
        statusText.setTextColor(WARNING)
        updateButtons()
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQUEST_OVERLAY && Settings.canDrawOverlays(this)) {
            launchService()
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        val granted = grantResults.isNotEmpty() &&
            grantResults[0] == PackageManager.PERMISSION_GRANTED
        when (requestCode) {
            REQUEST_RECORD_AUDIO -> {
                if (granted) requestAndStart()
                else {
                    statusText.text = "需要麦克风权限"
                    statusText.setTextColor(DANGER)
                    toast("需要麦克风权限才能转字幕")
                }
            }
            REQUEST_NOTIFICATIONS -> requestAndStart()
        }
    }

    // ------------------------------------------------------------------ guide
    private fun showGuide() {
        getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit().putBoolean("guided", true).apply()
        AlertDialog.Builder(this)
            .setTitle("悬浮字幕怎么用")
            .setMessage(
                "1. 点「开始悬浮字幕」，按提示开启悬浮窗与麦克风权限。\n" +
                    "2. 切到微信、浏览器或桌面，字幕会一直浮在最上层；" +
                    "按住字幕可拖动位置，点「收起」变成细长条。\n" +
                    "3. 全程离线、不联网；每次开始自动新建 txt 存到「下载/离线字幕」。\n\n" +
                    "注意：系统不允许普通应用直接读取微信语音或电话里的声音，" +
                    "需要开外放、由麦克风拾音；屏幕上的文字可用系统无障碍放大。"
            )
            .setPositiveButton("知道了", null)
            .show()
    }

    // --------------------------------------------------------------- settings
    private fun showSettings() {
        val prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
        val sizes = arrayOf("28 号", "36 号（推荐）", "48 号（特大）")
        val sizeValues = intArrayOf(28, 36, 48)
        val themes = arrayOf("高对比黑白（推荐）", "深色", "暖色护眼")
        val themeValues = arrayOf("high_contrast", "dark", "warm")
        val lines = arrayOf("3 行", "5 行", "8 行")
        val lineValues = intArrayOf(3, 5, 8)

        var pickedSize = prefs.getInt("font_size", 36)
        var pickedTheme = prefs.getString("theme", "high_contrast") ?: "high_contrast"
        var pickedLines = prefs.getInt("max_lines", 5)

        val items = arrayOf(
            "悬浮字号：${sizes[sizeValues.indexOf(pickedSize).coerceAtLeast(0)]}",
            "配色主题：${themes[themeValues.indexOf(pickedTheme).coerceAtLeast(0)]}",
            "展开显示：${lines[lineValues.indexOf(pickedLines).coerceAtLeast(0)]}",
            "重新查看使用说明",
            "关于与免责声明",
            "分享本次字幕文本"
        )
        AlertDialog.Builder(this)
            .setTitle("悬浮字幕设置")
            .setItems(items) { _, which ->
                when (which) {
                    0 -> AlertDialog.Builder(this)
                        .setTitle("悬浮字号")
                        .setSingleChoiceItems(
                            sizes,
                            sizeValues.indexOf(pickedSize).coerceAtLeast(0)
                        ) { d, i ->
                            pickedSize = sizeValues[i]
                            prefs.edit().putInt("font_size", pickedSize).apply()
                            d.dismiss()
                            notifySettingsChanged()
                        }.show()
                    1 -> AlertDialog.Builder(this)
                        .setTitle("配色主题")
                        .setSingleChoiceItems(
                            themes,
                            themeValues.indexOf(pickedTheme).coerceAtLeast(0)
                        ) { d, i ->
                            pickedTheme = themeValues[i]
                            prefs.edit().putString("theme", pickedTheme).apply()
                            d.dismiss()
                            notifySettingsChanged()
                        }.show()
                    2 -> AlertDialog.Builder(this)
                        .setTitle("展开显示行数")
                        .setSingleChoiceItems(
                            lines,
                            lineValues.indexOf(pickedLines).coerceAtLeast(0)
                        ) { d, i ->
                            pickedLines = lineValues[i]
                            prefs.edit().putInt("max_lines", pickedLines).apply()
                            d.dismiss()
                            notifySettingsChanged()
                        }.show()
                    3 -> showGuide()
                    4 -> showCredits()
                    5 -> shareTranscript()
                }
            }
            .setNegativeButton("关闭", null)
            .show()
    }

    private fun notifySettingsChanged() {
        val intent = Intent(this, CaptionService::class.java).apply {
            action = CaptionService.ACTION_SETTINGS_CHANGED
        }
        startService(intent)
    }

    // ------------------------------------------------------------ display
    private fun clearDisplay() {
        if (serviceRunning) return
        lastTranscript.setLength(0)
        transcriptView.text = ""
        updateButtons()
    }

    private fun shareTranscript() {
        if (lastTranscript.isEmpty()) {
            toast("还没有可分享的字幕")
            return
        }
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, "离线字幕")
            putExtra(Intent.EXTRA_TEXT, lastTranscript.toString())
        }
        startActivity(Intent.createChooser(intent, "分享字幕"))
    }

    private fun showCredits() {
        AlertDialog.Builder(this)
            .setTitle("关于离线字幕")
            .setMessage(
                "模型：SenseVoice-Small\n" +
                    "作者/版权：Alibaba Group / FunAudioLLM\n" +
                    "模型许可：FunASR Model Open Source License v1.1\n" +
                    "VAD：Silero VAD（MIT）\n" +
                    "推理：sherpa-onnx（Apache-2.0）\n\n" +
                    "本工具不是医疗器械，不能替代助听器或人工耳蜗。\n" +
                    "字幕可能错字、漏字、延迟；不要用于医疗、报警、驾驶等安全关键场景。"
            )
            .setPositiveButton("好", null)
            .show()
    }

    private fun toast(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    }

    // ------------------------------------------------------------ self test
    /** 调试自检，仅通过 adb --ez self_test true 触发，不加载常驻模型。 */
    private fun runSelfTest() {
        thread(name = "self-test", isDaemon = true) {
            var vad: Vad? = null
            var recognizer: OfflineRecognizer? = null
            try {
                val vadConfig = VadModelConfig(
                    sileroVadModelConfig = SileroVadModelConfig(
                        model = "silero_vad.onnx",
                        threshold = 0.5f,
                        minSilenceDuration = 0.35f,
                        minSpeechDuration = 0.25f,
                        windowSize = 512,
                        maxSpeechDuration = 8.0f
                    ),
                    sampleRate = SAMPLE_RATE,
                    numThreads = 1,
                    provider = "cpu",
                    debug = false
                )
                vad = Vad(assetManager = assets, config = vadConfig)
                val recognizerConfig = OfflineRecognizerConfig(
                    featConfig = FeatureConfig(sampleRate = SAMPLE_RATE, featureDim = 80),
                    modelConfig = OfflineModelConfig(
                        senseVoice = OfflineSenseVoiceModelConfig(
                            model = "sense-voice/model.int8.onnx",
                            language = "zh",
                            useInverseTextNormalization = true
                        ),
                        tokens = "sense-voice/tokens.txt",
                        numThreads = 2,
                        provider = "cpu",
                        debug = false
                    )
                )
                recognizer = OfflineRecognizer(assetManager = assets, config = recognizerConfig)

                val wave = WaveReader.readWave(assets, "test/zh.wav")
                val currentVad = vad ?: error("VAD not ready")
                val currentRecognizer = recognizer ?: error("Recognizer not ready")
                val result = StringBuilder()
                var start = 0
                while (start < wave.samples.size) {
                    val end = minOf(start + BLOCK_SIZE, wave.samples.size)
                    currentVad.acceptWaveform(wave.samples.copyOfRange(start, end))
                    while (!currentVad.empty()) {
                        val segment = currentVad.front()
                        val text = decode(currentRecognizer, segment.samples)
                        currentVad.pop()
                        if (text.isNotBlank()) {
                            if (result.isNotEmpty()) result.append("\n")
                            result.append(polish(text))
                        }
                    }
                    start = end
                }
                currentVad.flush()
                while (!currentVad.empty()) {
                    val segment = currentVad.front()
                    val text = decode(currentRecognizer, segment.samples)
                    currentVad.pop()
                    if (text.isNotBlank()) {
                        if (result.isNotEmpty()) result.append("\n")
                        result.append(polish(text))
                    }
                }
                mainHandler.post {
                    transcriptView.text = "自检识别（VAD+模型）：\n${result.ifEmpty { "（无结果）" }}"
                    statusText.text = "自检完成"
                    statusText.setTextColor(ACCENT)
                }
            } catch (t: Throwable) {
                Log.e(TAG, "self test failed", t)
                mainHandler.post {
                    statusText.text = "自检失败：${t.message}"
                    statusText.setTextColor(DANGER)
                }
            } finally {
                try {
                    vad?.release()
                } catch (_: Throwable) {
                }
                try {
                    recognizer?.release()
                } catch (_: Throwable) {
                }
            }
        }
    }

    private fun decode(recognizer: OfflineRecognizer, samples: FloatArray): String {
        var stream: com.k2fsa.sherpa.onnx.OfflineStream? = null
        return try {
            stream = recognizer.createStream()
            stream.acceptWaveform(samples, SAMPLE_RATE)
            recognizer.decode(stream)
            recognizer.getResult(stream).text
        } finally {
            try {
                stream?.release()
            } catch (_: Throwable) {
            }
        }
    }

    private fun polish(text: String): String {
        var result = text.trim().replace(Regex("\\s+"), " ")
        if (result.isEmpty()) return ""
        val end = result.last()
        if (end != '。' && end != '！' && end != '？' &&
            end != '!' && end != '?' && end != '…'
        ) {
            result += "。"
        }
        return result
    }
}
