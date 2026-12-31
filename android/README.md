# Android 版（离线字幕）

面向华为 Mate70（HarmonyOS 4.x）的 Android 测试版。使用 Kotlin + sherpa-onnx + SenseVoice-Small int8，运行时不联网。

## 当前状态

- v0.2.0 悬浮版：桌面悬浮字幕 + 前台服务，切到微信/桌面/锁屏后持续识别。
- APK：`OfflineCaption-v0.2.0-floating-android-arm64.apk`（由 GitHub Actions 构建并发布在 Releases 预发布版本）
- 架构：arm64-v8a
- minSdk：29（Android 10+）
- 测试签名：当前 release 构建使用本机 debug key，适合测试；正式发布前应换成独立 release keystore。
- 已在 Android 15 x86_64 模拟器上验证：模型加载、VAD+ASR 自检。
- **尚未在真实华为手机上验证麦克风采集与悬浮窗权限**；需要实机测试。

## 构建

### 要求

- JDK 17 或 21（本机使用 JDK 21）
- Android SDK Platform 35
- Android Build-Tools 35.0.0
- Gradle Wrapper（已包含）

### 准备模型资源

先在仓库根目录下载桌面端模型：

```powershell
python scripts/download_models.py
python android/scripts/prepare_assets.py
```

`prepare_assets.py` 会把下面文件复制到 Android assets：

- SenseVoice：`model.int8.onnx`、`tokens.txt`
- Silero VAD：`silero_vad.onnx`
- 自检音频：`zh.wav`

这些大文件不提交到 Git；`.gitignore` 已排除。

### 构建 APK

**云端构建（推荐，无需本机 JDK / Android SDK）**：推送到 `main` 的 `android/**` 改动会自动触发
`.github/workflows/build-android.yml`，下载模型、编译 APK 并发布到 Releases 的
`v0.2.0-floating` 预发布版本，也可在 Actions 页面手动点「Run workflow」。

本机构建：

```powershell
cd android
.\gradlew.bat assembleRelease
```

输出：

```text
android/app/build/outputs/apk/release/app-release.apk
```

首次运行需要下载 Gradle 依赖；之后可离线构建。

### 签名

`app/build.gradle.kts` 目前把 release 构建配置为使用 debug signing config，方便测试。正式发布前请：

1. 生成独立的 release keystore；
2. 在本地配置签名，不要把 keystore/密码提交到 Git；
3. 用正式签名重新构建，并保留 key 以便后续升级。

## 功能

- **桌面悬浮字幕**：可拖动悬浮窗，默认大字卡（36 号），点「收起」变细长胶囊
- **后台持续转字幕**：前台服务 + 常驻通知，切到微信/桌面/锁屏不会停；麦克风被占用时自动重连
- **个性化设置**：字号 28/36/48、高对比黑白/深色/暖色护眼三套主题、展开显示 3/5/8 行
- 悬浮窗按钮：收起/展开、暂停/继续、停止、设置
- 麦克风采集（AudioRecord，16 kHz 单声道 PCM16）
- Silero VAD 切句
- SenseVoice-Small 中文识别
- 识别结果自动保存到：
  - Android 10+：`下载/离线字幕/字幕_YYYYMMDD_HHMMSS.txt`（MediaStore）
  - 失败时回退到应用专属目录
  - txt 每句保留 `[HH:MM:SS]`，界面与悬浮窗不重复显示逐句时间戳
- 「分享本次字幕文本」通过系统分享发送当前字幕
- 无 INTERNET 权限；不保存 wav
- 每次开始新建 txt，不覆盖上一次记录

## 首次使用与权限

1. 首次打开会弹出「悬浮字幕怎么用」说明。
2. 点「开始悬浮字幕」后依次授权：
   - 麦克风权限；
   - **显示在其他应用上层**（悬浮窗）：华为路径一般为「设置 → 应用 → 离线字幕 → 显示在其他应用上层 / 悬浮窗管理」，授权后返回应用自动开始；
   - 通知权限（Android 13+）：常驻通知不能单独关闭，关掉等于停止后台录音；
   - 电池优化白名单：建议设置，防止国产 ROM 锁屏后冻结后台。
3. 开始后切到微信/桌面，字幕浮在最上层；按住字幕拖动换位置。

## 已知限制

- 普通应用无法读取系统混音：微信语音条、视频声音、电话音频需**开外放**由麦克风拾音；屏幕已有文字可用系统无障碍放大。
- 悬浮窗权限与省电策略因 ROM 而异，华为 HarmonyOS 4.x 需真机实测确认入口与保活效果。
- 没有灰色临时预览；停顿后才显示整段文字。
- 没有独立标点模型，只在每段末尾补「。」。
- 连续说话每 6 秒强制切一段。
- VAD 起点偶尔漏掉句首 1 个字。
- 不做说话人分离。
- 远距离、噪声、口音会影响准确率。
- 不是医疗器械，不能替代助听器/人工耳蜗；不能用于医疗、报警、驾驶等安全关键场景。
- 当前仅在模拟器上验证模型路径，真实华为手机需要测试录音权限、麦克风、悬浮窗和文件保存。

## 自检（调试用）

安装 APK 后，可以用 adb 启动自检（会使用 assets 中的 `test/zh.wav`）：

```powershell
adb shell am start -n com.hongzhou.offlinecaption/.MainActivity --ez self_test true
```

自检只用于开发验证，普通用户直接点「开始字幕」即可。

## 文件

```text
android/
├─ app/src/main/java/com/hongzhou/offlinecaption/MainActivity.kt
├─ app/src/main/java/com/hongzhou/offlinecaption/CaptionService.kt
├─ app/src/main/java/com/hongzhou/offlinecaption/CaptionEngine.kt
├─ app/src/main/java/com/hongzhou/offlinecaption/FloatingCaptionView.kt
├─ app/src/main/AndroidManifest.xml
├─ app/libs/sherpa-onnx-2.0.4.aar
├─ app/src/main/assets/licenses/
├─ app/src/main/res/
├─ scripts/prepare_assets.py
└─ gradlew / gradlew.bat / gradle/
```
