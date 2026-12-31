package com.hongzhou.offlinecaption

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.util.Log
import android.widget.Toast
import java.util.ArrayDeque

/**
 * 前台服务：切换微信/桌面/锁屏时持续录音与识别，并承载桌面悬浮字幕。
 * 常驻通知是 Android 10+ 后台录音的硬性要求，也是用户随时回到字幕的入口。
 */
class CaptionService : Service() {
    companion object {
        const val ACTION_START = "com.hongzhou.offlinecaption.START"
        const val ACTION_STOP = "com.hongzhou.offlinecaption.STOP"
        const val ACTION_TOGGLE_PAUSE = "com.hongzhou.offlinecaption.TOGGLE_PAUSE"
        const val ACTION_SETTINGS_CHANGED = "com.hongzhou.offlinecaption.SETTINGS_CHANGED"

        const val EVENT_STATUS = "com.hongzhou.offlinecaption.EVENT_STATUS"
        const val EVENT_SEGMENT = "com.hongzhou.offlinecaption.EVENT_SEGMENT"
        const val EVENT_STOPPED = "com.hongzhou.offlinecaption.EVENT_STOPPED"
        const val EVENT_ERROR = "com.hongzhou.offlinecaption.EVENT_ERROR"

        const val EXTRA_TEXT = "text"
        const val EXTRA_OK = "ok"
        const val EXTRA_STAMPED = "stamped"
        const val EXTRA_FOOTER = "footer"

        private const val TAG = "OfflineCaption"
        private const val CHANNEL_ID = "caption_live"
        private const val NOTIFICATION_ID = 2026
        private const val PREFS_NAME = "caption_prefs"
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val recentSegments = ArrayDeque<String>()
    private var engine: CaptionEngine? = null
    private var floating: FloatingCaptionView? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> startLive()
            ACTION_STOP -> stopSelf()
            ACTION_TOGGLE_PAUSE -> togglePause()
            ACTION_SETTINGS_CHANGED -> rebuildFloating()
            else -> if (engine == null) startLive()
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        floating?.hide()
        floating = null
        engine?.release()
        engine = null
        recentSegments.clear()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    private fun readSettings(): CaptionSettings {
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return CaptionSettings(
            fontSize = prefs.getInt("font_size", 36),
            theme = prefs.getString("theme", "high_contrast") ?: "high_contrast",
            maxLines = prefs.getInt("max_lines", 5),
            expanded = prefs.getBoolean("expanded", true)
        )
    }

    private fun startLive() {
        if (engine?.isRunning() == true) return
        postNotification("正在听 · 切换应用也会继续")
        try {
            startForeground(
                NOTIFICATION_ID,
                buildNotification("正在听 · 切换应用也会继续"),
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            )
        } catch (t: Throwable) {
            Log.e(TAG, "startForeground failed", t)
        }

        val currentEngine = CaptionEngine(
            context = applicationContext,
            callbacks = object : CaptionEngine.Callbacks {
                override fun onStatus(text: String, ok: Boolean) {
                    mainHandler.post {
                        postNotification(text)
                        floating?.setStatus(text, ok)
                        broadcast(EVENT_STATUS) {
                            putExtra(EXTRA_TEXT, text)
                            putExtra(EXTRA_OK, ok)
                        }
                    }
                }

                override fun onSegment(polishedText: String, stampedLine: String) {
                    mainHandler.post {
                        recentSegments.addLast(polishedText)
                        while (recentSegments.size > 8) recentSegments.removeFirst()
                        floating?.pushSegment(polishedText)
                        broadcast(EVENT_SEGMENT) {
                            putExtra(EXTRA_TEXT, polishedText)
                            putExtra(EXTRA_STAMPED, stampedLine)
                        }
                    }
                }

                override fun onError(message: String) {
                    mainHandler.post {
                        postNotification(message)
                        floating?.setStatus(message, false)
                        broadcast(EVENT_ERROR) { putExtra(EXTRA_TEXT, message) }
                        Toast.makeText(applicationContext, message, Toast.LENGTH_LONG).show()
                        stopSelf()
                    }
                }

                override fun onStopped(footer: String) {
                    mainHandler.post {
                        broadcast(EVENT_STOPPED) { putExtra(EXTRA_FOOTER, footer) }
                        stopSelf()
                    }
                }
            }
        )
        engine = currentEngine
        ensureFloating()
        currentEngine.start()
    }

    private fun ensureFloating() {
        if (floating?.isShown() == true) return
        if (!Settings.canDrawOverlays(this)) {
            broadcast(EVENT_ERROR) {
                putExtra(EXTRA_TEXT, "字幕已在后台运行，但还没开启「显示在其他应用上层」权限，请回到应用开启后悬浮显示。")
            }
            return
        }
        val view = FloatingCaptionView(
            context = this,
            settings = readSettings(),
            callbacks = object : FloatingCaptionView.Callbacks {
                override fun onTogglePause() = togglePause()
                override fun onStop() = stopSelf()
                override fun onOpenSettings() {
                    val intent = Intent(applicationContext, MainActivity::class.java).apply {
                        flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
                        putExtra("open_settings", true)
                    }
                    startActivity(intent)
                }
                override fun onExpandedChanged(expanded: Boolean) {
                    getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                        .edit().putBoolean("expanded", expanded).apply()
                }
            }
        )
        for (line in recentSegments) view.pushSegment(line)
        view.setStatus("正在听 · 切换应用也会继续", true)
        try {
            view.show()
            floating = view
        } catch (t: Throwable) {
            Log.e(TAG, "show floating window failed", t)
            broadcast(EVENT_ERROR) {
                putExtra(EXTRA_TEXT, "悬浮窗无法创建：${t.message}")
            }
        }
    }

    private fun rebuildFloating() {
        val old = floating
        old?.hide()
        floating = null
        ensureFloating()
        engine?.let { floating?.setPaused(it.isPaused()) }
    }

    private fun togglePause() {
        val current = engine ?: return
        val next = !current.isPaused()
        current.setPaused(next)
        floating?.setPaused(next)
        broadcast(EVENT_STATUS) {
            putExtra(EXTRA_TEXT, if (next) "已暂停 · 点继续恢复" else "正在听 · 切换应用也会继续")
            putExtra(EXTRA_OK, !next)
        }
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        val channel = NotificationChannel(
            CHANNEL_ID,
            "离线字幕后台运行",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "切到微信或其他应用时保持字幕运行"
            setShowBadge(false)
        }
        manager.createNotificationChannel(channel)
    }

    private fun buildNotification(text: String): Notification {
        val openApp = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP
            },
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("离线字幕 · 本机离线")
            .setContentText(text)
            .setContentIntent(openApp)
            .setOngoing(true)
            .setCategory(Notification.CATEGORY_SERVICE)
            .build()
    }

    private fun postNotification(text: String) {
        try {
            val manager = getSystemService(NotificationManager::class.java) ?: return
            manager.notify(NOTIFICATION_ID, buildNotification(text))
        } catch (t: Throwable) {
            Log.w(TAG, "postNotification failed", t)
        }
    }

    private fun broadcast(action: String, fill: Intent.() -> Unit) {
        val intent = Intent(action).setPackage(packageName)
        intent.fill()
        sendBroadcast(intent)
    }
}
