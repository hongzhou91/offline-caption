# Android 版（离线字幕）

面向华为 Mate70（HarmonyOS 4.x）的 Android 测试版。使用 Kotlin + sherpa-onnx + SenseVoice-Small int8，运行时不联网。

## 当前状态

- APK：`OfflineCaption-v0.1.0-android-arm64.apk`（约 243 MB）
- 架构：arm64-v8a
- minSdk：29（Android 10+）
- 测试签名：当前 release 构建使用本机 debug key，适合测试；正式发布前应换成独立 release keystore。
- 已在 Android 15 x86_64 模拟器上验证：模型加载、VAD+ASR 自检。
- **尚未在真实华为手机上验证麦克风采集**；需要实机测试。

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

- 麦克风采集（AudioRecord，16 kHz 单声道 PCM16）
- Silero VAD 切句
- SenseVoice-Small 中文识别
- 识别结果自动保存到：
  - Android 10+：`下载/离线字幕/字幕_YYYYMMDD_HHMMSS.txt`（MediaStore）
  - 失败时回退到应用专属目录
- 「分享文本」通过系统分享发送当前字幕
- 无 INTERNET 权限；不保存 wav
- 每次开始新建 txt，不覆盖上一次记录

## 已知限制

- 没有灰色临时预览；停顿后才显示整段文字。
- 没有独立标点模型，只在每段末尾补「。」。
- 连续说话每 6 秒强制切一段。
- VAD 起点偶尔漏掉句首 1 个字。
- 不做说话人分离。
- 远距离、噪声、口音会影响准确率。
- 不是医疗器械，不能替代助听器/人工耳蜗；不能用于医疗、报警、驾驶等安全关键场景。
- 当前仅在模拟器上验证模型路径，真实华为手机需要测试录音权限、麦克风和文件保存。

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
├─ app/src/main/AndroidManifest.xml
├─ app/libs/sherpa-onnx-2.0.4.aar
├─ app/src/main/assets/licenses/
├─ app/src/main/res/
├─ scripts/prepare_assets.py
└─ gradlew / gradlew.bat / gradle/
```
