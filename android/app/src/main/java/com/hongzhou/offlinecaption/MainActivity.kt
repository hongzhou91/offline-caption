package com.hongzhou.offlinecaption

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.text.method.ScrollingMovementMethod
import android.util.Log
import android.view.View
import android.view.WindowManager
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
import java.io.BufferedWriter
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStreamWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.concurrent.thread

class MainActivity : Activity() {
    companion object {
        private const val TAG = "OfflineCaption"
        private const val REQUEST_RECORD_AUDIO = 200
        private const val SAMPLE_RATE = 16000
        private const val BLOCK_SIZE = 512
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

    @Volatile
    private var isRecording = false

    @Volatile
    private var workerRunning = false

    private var modelReady = false
    private var modelError: String? = null
    private var selfTestRequested = false

    private var recognizer: OfflineRecognizer? = null
    private var vad: Vad? = null
    private var audioRecord: AudioRecord? = null
    private var recordingThread: Thread? = null

    private var sessionWriter: BufferedWriter? = null
    private var sessionUri: Uri? = null
    private var sessionPath = ""
    private var segmentCount = 0
    private var speechSamples = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = BG
        window.navigationBarColor = BG
        selfTestRequested = intent.getBooleanExtra("self_test", false)

        buildUi()

        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
        }

        initModels()
    }

    private fun dp(value: Int): Int {
        return (value * resources.displayMetrics.density).toInt()
    }

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(BG)
            setPadding(dp(20), dp(18), dp(20), dp(14))
            fitsSystemWindows = true
        }

        val title = TextView(this).apply {
            text = "离线字幕"
            textSize = 28f
            setTextColor(TEXT)
            setTypeface(typeface, Typeface.BOLD)
        }
        root.addView(title)

        val subtitle = TextView(this).apply {
            text = "本机离线 · 中文语音识别 · 不上传"
            textSize = 12f
            setTextColor(MUTED)
        }
        root.addView(subtitle)

        statusText = TextView(this).apply {
            text = "正在加载离线模型…"
            textSize = 13f
            setTextColor(WARNING)
            setPadding(0, dp(8), 0, dp(8))
        }
        root.addView(statusText)

        startButton = makeButton("开始字幕", ACCENT, ACCENT_DARK)
        stopButton = makeButton("停止", CARD, TEXT)
        clearButton = makeButton("清空", CARD, TEXT)
        shareButton = makeButton("分享文本", CARD, TEXT)

        root.addView(buttonRow(startButton, stopButton))
        root.addView(buttonRow(clearButton, shareButton))

        startButton.isEnabled = false
        stopButton.isEnabled = false
        clearButton.isEnabled = true
        shareButton.isEnabled = false

        startButton.setOnClickListener { startSession() }
        stopButton.setOnClickListener { stopSession() }
        clearButton.setOnClickListener { clearDisplay() }
        shareButton.setOnClickListener { shareTranscript() }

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
            text = "点击「开始字幕」，对着麦克风说话。\n识别结果会自动保存为 txt。\n\n建议：面对面 1~2 米；会议时用外接麦克风。"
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
            text = "保存：未开始"
            textSize = 11f
            setTextColor(MUTED)
            setPadding(0, dp(2), 0, dp(4))
        }
        root.addView(fileText)

        val credit = TextView(this).apply {
            text = "模型：SenseVoice / FunAudioLLM（FunASR 许可）· 本工具不是医疗器械 · 点击查看说明"
            textSize = 11f
            setTextColor(MUTED)
            setPadding(0, 0, 0, dp(4))
            setOnClickListener { showCredits() }
        }
        root.addView(credit)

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
            ).apply {
                topMargin = dp(6)
            }
            addView(
                left,
                LinearLayout.LayoutParams(0, dp(56), 1f).apply {
                    marginEnd = dp(8)
                }
            )
            addView(
                right,
                LinearLayout.LayoutParams(0, dp(56), 1f)
            )
        }
    }

    private fun initModels() {
        if (modelReady || modelError != null) return

        thread(name = "model-loader", isDaemon = true) {
            var loadedVad: Vad? = null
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
                loadedVad = Vad(assetManager = assets, config = vadConfig)

                val recognizerConfig = OfflineRecognizerConfig(
                    featConfig = FeatureConfig(
                        sampleRate = SAMPLE_RATE,
                        featureDim = 80
                    ),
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
                val loadedRecognizer = OfflineRecognizer(
                    assetManager = assets,
                    config = recognizerConfig
                )

                runOnUiThread {
                    vad = loadedVad
                    recognizer = loadedRecognizer
                    modelReady = true
                    statusText.text = "离线模型已就绪"
                    statusText.setTextColor(ACCENT)
                    updateButtons()
                    if (selfTestRequested) {
                        runSelfTest()
                    }
                }
            } catch (t: Throwable) {
                Log.e(TAG, "model init failed", t)
                try {
                    loadedVad?.release()
                } catch (_: Throwable) {
                }
                runOnUiThread {
                    modelError = t.message ?: t.javaClass.simpleName
                    statusText.text = "模型加载失败：$modelError"
                    statusText.setTextColor(DANGER)
                    updateButtons()
                }
            }
        }
    }

    private fun runSelfTest() {
        thread(name = "self-test", isDaemon = true) {
            try {
                val wave = WaveReader.readWave(assets, "test/zh.wav")
                val currentVad = vad ?: error("VAD not ready")
                currentVad.reset()
                val result = StringBuilder()
                var start = 0
                while (start < wave.samples.size) {
                    val end = minOf(start + BLOCK_SIZE, wave.samples.size)
                    currentVad.acceptWaveform(wave.samples.copyOfRange(start, end))
                    while (!currentVad.empty()) {
                        val segment = currentVad.front()
                        val text = transcribe(segment.samples)
                        currentVad.pop()
                        if (text.isNotBlank()) {
                            if (result.isNotEmpty()) result.append("\n")
                            result.append(polishText(text))
                        }
                    }
                    start = end
                }
                currentVad.flush()
                while (!currentVad.empty()) {
                    val segment = currentVad.front()
                    val text = transcribe(segment.samples)
                    currentVad.pop()
                    if (text.isNotBlank()) {
                        if (result.isNotEmpty()) result.append("\n")
                        result.append(polishText(text))
                    }
                }
                mainHandler.post {
                    transcriptView.text =
                        "自检识别（VAD+模型）：\n${result.ifEmpty { "（无结果）" }}"
                    statusText.text = "自检完成"
                    statusText.setTextColor(ACCENT)
                    scrollView.post { scrollView.fullScroll(View.FOCUS_DOWN) }
                }
            } catch (t: Throwable) {
                Log.e(TAG, "self test failed", t)
                mainHandler.post {
                    statusText.text = "自检失败：${t.message}"
                    statusText.setTextColor(DANGER)
                }
            }
        }
    }

    private fun updateButtons() {
        startButton.isEnabled = modelReady && !workerRunning
        stopButton.isEnabled = isRecording
        clearButton.isEnabled = !isRecording
        shareButton.isEnabled = !isRecording && lastTranscript.isNotEmpty()
    }

    private fun startSession() {
        if (isRecording || workerRunning) return
        if (!modelReady || recognizer == null || vad == null) {
            toast("模型还没就绪，请稍等")
            return
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
            return
        }

        if (!openSession()) return
        if (!initAudioRecord()) {
            closeSession("启动失败")
            updateButtons()
            return
        }

        vad?.reset()
        speechSamples = 0
        segmentCount = 0
        lastTranscript.setLength(0)
        transcriptView.text = ""

        isRecording = true
        workerRunning = true
        statusText.text = "正在听…"
        statusText.setTextColor(ACCENT)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        try {
            audioRecord?.startRecording()
        } catch (t: Throwable) {
            Log.e(TAG, "startRecording failed", t)
            isRecording = false
            workerRunning = false
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            closeSession("启动失败")
            updateButtons()
            toast("无法启动麦克风：${t.message}")
            return
        }

        updateButtons()
        recordingThread = thread(name = "audio-worker", isDaemon = true) {
            processSamples()
        }
    }

    private fun initAudioRecord(): Boolean {
        return try {
            val minBuf = AudioRecord.getMinBufferSize(
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            audioRecord = AudioRecord(
                MediaRecorder.AudioSource.MIC,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuf, 4096)
            )
            if (audioRecord?.state != AudioRecord.STATE_INITIALIZED) {
                audioRecord?.release()
                audioRecord = null
                toast("无法初始化麦克风")
                false
            } else {
                true
            }
        } catch (t: Throwable) {
            Log.e(TAG, "initAudioRecord failed", t)
            audioRecord = null
            toast("无法初始化麦克风：${t.message}")
            false
        }
    }

    private fun openSession(): Boolean {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val name = "字幕_$stamp.txt"
        return try {
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                put(MediaStore.MediaColumns.MIME_TYPE, "text/plain")
                put(
                    MediaStore.MediaColumns.RELATIVE_PATH,
                    Environment.DIRECTORY_DOWNLOADS + "/离线字幕"
                )
            }
            val uri = contentResolver.insert(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                values
            )
            val output = if (uri != null) contentResolver.openOutputStream(uri) else null
            if (uri != null && output != null) {
                sessionUri = uri
                sessionWriter = BufferedWriter(
                    OutputStreamWriter(output, Charsets.UTF_8)
                )
                sessionPath = "下载/离线字幕/$name"
            } else {
                val dir = getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS) ?: filesDir
                val file = File(dir, name)
                sessionUri = null
                sessionWriter = BufferedWriter(
                    OutputStreamWriter(FileOutputStream(file), Charsets.UTF_8)
                )
                sessionPath = file.absolutePath
            }
            sessionWriter?.write(
                "# 离线字幕 · " +
                    SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date()) +
                    "\n\n"
            )
            sessionWriter?.flush()
            fileText.text = "保存：$sessionPath"
            true
        } catch (t: Throwable) {
            Log.e(TAG, "openSession failed", t)
            closeSession("创建文件失败")
            toast("无法创建 txt：${t.message}")
            false
        }
    }

    private fun closeSession(footer: String?) {
        val writer = sessionWriter
        sessionWriter = null
        sessionUri = null
        if (writer == null) return
        try {
            if (footer != null) {
                val now = SimpleDateFormat(
                    "yyyy-MM-dd HH:mm:ss",
                    Locale.US
                ).format(Date())
                writer.write("# $footer · $now\n")
            }
            writer.flush()
            writer.close()
        } catch (t: Throwable) {
            Log.e(TAG, "closeSession failed", t)
        }
    }

    private fun stopSession() {
        if (!isRecording) return
        isRecording = false
        startButton.isEnabled = false
        stopButton.isEnabled = false
        statusText.text = "正在结束…"
        statusText.setTextColor(WARNING)
        try {
            audioRecord?.stop()
        } catch (t: Throwable) {
            Log.e(TAG, "stop audio failed", t)
        }
    }

    private fun processSamples() {
        val buffer = ShortArray(BLOCK_SIZE)
        try {
            while (isRecording) {
                val record = audioRecord ?: break
                val read = record.read(buffer, 0, buffer.size)
                if (read <= 0) continue

                val samples = FloatArray(read) { buffer[it] / 32768.0f }
                val currentVad = vad ?: break
                currentVad.acceptWaveform(samples)
                processSegments()

                if (currentVad.isSpeechDetected()) {
                    speechSamples += read
                    if (speechSamples >= SAMPLE_RATE * 6) {
                        currentVad.flush()
                        processSegments()
                        speechSamples = 0
                    }
                } else {
                    speechSamples = 0
                }
            }
            vad?.flush()
            processSegments()
        } catch (t: Throwable) {
            Log.e(TAG, "worker failed", t)
            mainHandler.post { toast("识别异常：${t.message}") }
        } finally {
            finishSession()
        }
    }

    private fun processSegments() {
        val currentVad = vad ?: return
        while (!currentVad.empty()) {
            val segment = currentVad.front()
            val text = transcribe(segment.samples)
            currentVad.pop()
            if (text.isBlank()) continue

            val timestamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
            val line = "[$timestamp] ${polishText(text)}\n"
            synchronized(this) {
                sessionWriter?.write(line)
                sessionWriter?.flush()
            }
            segmentCount++
            lastTranscript.append(line)

            mainHandler.post {
                transcriptView.append(line)
                scrollView.post { scrollView.fullScroll(View.FOCUS_DOWN) }
                statusText.text = "已识别 $segmentCount 段"
                statusText.setTextColor(ACCENT)
                updateButtons()
            }
        }
    }

    private fun transcribe(samples: FloatArray): String {
        val currentRecognizer = recognizer ?: return ""
        var stream: com.k2fsa.sherpa.onnx.OfflineStream? = null
        return try {
            stream = currentRecognizer.createStream()
            stream.acceptWaveform(samples, SAMPLE_RATE)
            currentRecognizer.decode(stream)
            currentRecognizer.getResult(stream).text
        } catch (t: Throwable) {
            Log.e(TAG, "transcribe failed", t)
            ""
        } finally {
            try {
                stream?.release()
            } catch (_: Throwable) {
            }
        }
    }

    private fun polishText(text: String): String {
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

    private fun finishSession() {
        try {
            audioRecord?.stop()
        } catch (_: Throwable) {
        }
        try {
            audioRecord?.release()
        } catch (_: Throwable) {
        }
        audioRecord = null
        closeSession("结束")
        isRecording = false
        workerRunning = false
        speechSamples = 0

        mainHandler.post {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            statusText.text = "已停止 · 已保存"
            statusText.setTextColor(ACCENT)
            fileText.text = "保存：$sessionPath"
            updateButtons()
        }
    }

    private fun clearDisplay() {
        if (isRecording) return
        lastTranscript.setLength(0)
        transcriptView.text = ""
        segmentCount = 0
        statusText.text = "显示已清空（txt 文件保留）"
        statusText.setTextColor(MUTED)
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

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQUEST_RECORD_AUDIO) {
            if (grantResults.isNotEmpty() &&
                grantResults[0] == PackageManager.PERMISSION_GRANTED
            ) {
                statusText.text = if (modelReady) "离线模型已就绪" else "正在加载离线模型…"
                statusText.setTextColor(if (modelReady) ACCENT else WARNING)
            } else {
                statusText.text = "需要麦克风权限"
                statusText.setTextColor(DANGER)
                toast("需要麦克风权限才能转字幕")
            }
            updateButtons()
        }
    }

    override fun onPause() {
        super.onPause()
        if (isRecording) {
            stopSession()
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        if (recordingThread?.isAlive == true) {
            isRecording = false
            try {
                audioRecord?.stop()
            } catch (_: Throwable) {
            }
        } else {
            try {
                recognizer?.release()
            } catch (_: Throwable) {
            }
            try {
                vad?.release()
            } catch (_: Throwable) {
            }
            recognizer = null
            vad = null
        }
    }
}
