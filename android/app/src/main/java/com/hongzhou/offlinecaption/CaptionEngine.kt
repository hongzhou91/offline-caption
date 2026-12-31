package com.hongzhou.offlinecaption

import android.Manifest
import android.content.ContentValues
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Environment
import android.os.SystemClock
import android.provider.MediaStore
import android.util.Log
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineSenseVoiceModelConfig
import com.k2fsa.sherpa.onnx.SileroVadModelConfig
import com.k2fsa.sherpa.onnx.Vad
import com.k2fsa.sherpa.onnx.VadModelConfig
import java.io.BufferedWriter
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStreamWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.concurrent.thread

/**
 * 离线识别引擎：模型加载、麦克风采集、VAD 切句、识别、txt 存档与麦克风自恢复。
 * 由前台服务持有，与 Activity 生命周期解耦，切到微信/桌面后继续工作。
 */
class CaptionEngine(
    private val context: Context,
    private val callbacks: Callbacks,
) {
    interface Callbacks {
        fun onStatus(text: String, ok: Boolean)
        fun onSegment(polishedText: String, stampedLine: String)
        fun onError(message: String)
        fun onStopped(footer: String)
    }

    companion object {
        private const val TAG = "OfflineCaption"
        private const val SAMPLE_RATE = 16000
        private const val BLOCK_SIZE = 512
        private const val MAX_SPEECH_SECONDS = 6
        private const val STALL_MS = 5000L
        private const val RECOVER_TIMEOUT_MS = 30000L
    }

    @Volatile
    private var running = false

    @Volatile
    private var paused = false

    private var worker: Thread? = null
    private var recognizer: OfflineRecognizer? = null
    private var vad: Vad? = null
    private var audioRecord: AudioRecord? = null
    private var sessionWriter: BufferedWriter? = null
    private var sessionPath = ""

    private var speechSamples = 0
    private var segmentCount = 0
    private var lastStatus = ""
    private var lastAudioAt = 0L
    private var failureSince = 0L
    private var lastReopenAt = 0L

    fun isRunning(): Boolean = running
    fun isPaused(): Boolean = paused
    fun sessionPath(): String = sessionPath

    fun setPaused(value: Boolean) {
        paused = value
        if (value) {
            status("已暂停 · 点继续恢复", false)
        } else {
            status("正在听 · 切换应用也会继续", true)
        }
    }

    fun start() {
        if (running) return
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            callbacks.onError("需要麦克风权限才能转字幕")
            return
        }
        running = true
        paused = false
        failureSince = 0L
        worker = thread(name = "caption-engine", isDaemon = true) {
            work()
        }
    }

    fun stop(footer: String = "结束") {
        if (!running) return
        running = false
        paused = false
    }

    /** 释放模型与音频资源，仅在服务销毁时调用。 */
    fun release() {
        running = false
        releaseAudio()
        closeSession(null)
        try {
            vad?.release()
        } catch (_: Throwable) {
        }
        try {
            recognizer?.release()
        } catch (_: Throwable) {
        }
        vad = null
        recognizer = null
    }

    private fun work() {
        var footer = "结束"
        try {
            status("正在加载离线模型…", false)
            if (!ensureModels()) {
                callbacks.onError("离线模型加载失败，请重启应用")
                return
            }
            if (!openSession()) {
                callbacks.onError("无法创建字幕文件")
                return
            }
            status("正在听 · 切换应用也会继续", true)

            val buffer = ShortArray(BLOCK_SIZE)
            while (running) {
                if (paused) {
                    releaseAudio()
                    Thread.sleep(120)
                    continue
                }

                val now = SystemClock.elapsedRealtime()
                val record = audioRecord ?: reopenAudio(now)
                if (record == null) {
                    if (failureSince > 0L && now - failureSince > RECOVER_TIMEOUT_MS) {
                        callbacks.onError(
                            "麦克风一直被占用，已停止。请关闭占用麦克风的软件（如微信语音），" +
                                "或关闭系统声音设置里的麦克风独占模式后重试。"
                        )
                        footer = "麦克风长时间被占用"
                        break
                    }
                    Thread.sleep(400)
                    continue
                }

                val read = try {
                    record.read(buffer, 0, buffer.size)
                } catch (t: Throwable) {
                    Log.w(TAG, "audio read failed, reopening", t)
                    releaseAudio()
                    markFailure(now)
                    Thread.sleep(300)
                    continue
                }

                if (read <= 0) {
                    val stalled = lastAudioAt > 0L && now - lastAudioAt > STALL_MS
                    if (stalled) {
                        Log.w(TAG, "audio stream stalled, reopening")
                        releaseAudio()
                        markFailure(now)
                    }
                    Thread.sleep(80)
                    continue
                }

                lastAudioAt = now
                failureSince = 0L
                status("正在听 · 切换应用也会继续", true)

                val samples = FloatArray(read) { buffer[it] / 32768.0f }
                val currentVad = vad ?: break
                currentVad.acceptWaveform(samples)
                processSegments()

                if (currentVad.isSpeechDetected()) {
                    speechSamples += read
                    if (speechSamples >= SAMPLE_RATE * MAX_SPEECH_SECONDS) {
                        currentVad.flush()
                        processSegments()
                        speechSamples = 0
                    }
                } else {
                    speechSamples = 0
                }
            }

            try {
                vad?.flush()
                processSegments()
            } catch (t: Throwable) {
                Log.e(TAG, "final flush failed", t)
            }
        } catch (t: Throwable) {
            Log.e(TAG, "caption engine crashed", t)
            callbacks.onError("识别异常：${t.message ?: t.javaClass.simpleName}")
        } finally {
            releaseAudio()
            closeSession(footer)
            segmentCount = 0
            speechSamples = 0
            lastAudioAt = 0L
            running = false
            paused = false
            callbacks.onStopped(footer)
        }
    }

    private fun ensureModels(): Boolean {
        if (recognizer != null && vad != null) return true
        return try {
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
            val loadedVad = Vad(assetManager = context.assets, config = vadConfig)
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
            val loadedRecognizer = OfflineRecognizer(
                assetManager = context.assets,
                config = recognizerConfig
            )
            vad = loadedVad
            recognizer = loadedRecognizer
            true
        } catch (t: Throwable) {
            Log.e(TAG, "model init failed", t)
            false
        }
    }

    private fun reopenAudio(now: Long): AudioRecord? {
        if (now - lastReopenAt < 1000L) return null
        lastReopenAt = now
        return try {
            val minBuf = AudioRecord.getMinBufferSize(
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            val record = AudioRecord(
                MediaRecorder.AudioSource.MIC,
                SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuf, 4096)
            )
            if (record.state != AudioRecord.STATE_INITIALIZED) {
                record.release()
                null
            } else {
                record.startRecording()
                status("麦克风已自动重连", true)
                audioRecord = record
                lastAudioAt = now
                failureSince = 0L
                record
            }
        } catch (t: Throwable) {
            Log.w(TAG, "reopen audio failed", t)
            markFailure(now)
            null
        }
    }

    private fun markFailure(now: Long) {
        if (failureSince == 0L) {
            failureSince = now
            status("麦克风短暂中断，正在自动恢复…", false)
        }
    }

    private fun releaseAudio() {
        val record = audioRecord
        audioRecord = null
        try {
            record?.stop()
        } catch (_: Throwable) {
        }
        try {
            record?.release()
        } catch (_: Throwable) {
        }
    }

    private fun processSegments() {
        val currentVad = vad ?: return
        while (!currentVad.empty()) {
            val segment = currentVad.front()
            val text = transcribe(segment.samples)
            currentVad.pop()
            val polished = polishText(text)
            if (polished.isEmpty()) continue

            val timestamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
            val stampedLine = "[$timestamp] $polished\n"
            synchronized(this) {
                try {
                    sessionWriter?.write(stampedLine)
                    sessionWriter?.flush()
                } catch (t: Throwable) {
                    Log.e(TAG, "write transcript failed", t)
                }
            }
            segmentCount++
            callbacks.onSegment(polished, stampedLine)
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
            val uri = context.contentResolver.insert(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                values
            )
            val output = if (uri != null) context.contentResolver.openOutputStream(uri) else null
            if (uri != null && output != null) {
                sessionWriter = BufferedWriter(OutputStreamWriter(output, Charsets.UTF_8))
                sessionPath = "下载/离线字幕/$name"
            } else {
                val dir = context.getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS)
                    ?: context.filesDir
                sessionWriter = BufferedWriter(
                    OutputStreamWriter(FileOutputStream(File(dir, name)), Charsets.UTF_8)
                )
                sessionPath = File(dir, name).absolutePath
            }
            sessionWriter?.write(
                "# 离线字幕 · " +
                    SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date()) + "\n\n"
            )
            sessionWriter?.flush()
            true
        } catch (t: Throwable) {
            Log.e(TAG, "openSession failed", t)
            closeSession(null)
            false
        }
    }

    private fun closeSession(footer: String?) {
        val writer = sessionWriter
        sessionWriter = null
        if (writer == null) return
        try {
            if (footer != null) {
                val now = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
                writer.write("# $footer · $now\n")
            }
            writer.flush()
            writer.close()
        } catch (t: Throwable) {
            Log.e(TAG, "closeSession failed", t)
        }
    }

    private fun status(text: String, ok: Boolean) {
        if (text == lastStatus) return
        lastStatus = text
        callbacks.onStatus(text, ok)
    }
}
