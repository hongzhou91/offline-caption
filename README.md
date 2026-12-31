# 离线字幕 / Offline Caption

面向听障人士的 Windows 离线中文语音转字幕工具。

麦克风采集 → 本地 VAD 切句 → SenseVoice 中文识别 → 大字显示 → 自动保存 UTF-8 txt。**程序运行时不联网，音频不上传。**

> **重要提醒**：这不是医疗器械，不能替代助听器、人工耳蜗或其他听力辅助设备。字幕可能漏字、错字、延迟；不要把它用于医疗、报警、驾驶等安全关键场景。录制他人对话前请先告知并取得同意。

![离线字幕界面](docs/screenshot.png)

> 截图中的文字来自合成 TTS 测试音频，不代表真实对话；实际识别效果会受麦克风、距离、噪声和口音影响。

## 现状

- **Windows 原型 v0.1.0**：可以使用，但仍在早期阶段。
- **Android v0.2.0 悬浮版（预发布）**：增加桌面悬浮字幕和前台服务；arm64 APK，适合华为 HarmonyOS 4.x 测试。
- 中文为主，严格离线，不做说话人分离。
- 已提供 **Windows 免安装版**（Release 压缩包，不需要安装 Python）；源码版仍需要 Python。
- 华为 Mate70 已有 Android 测试版；iPhone 16、字幕眼镜是后续目标。

## 适合谁

- 听障人士、听力下降的老人，在面对面 1~2 米或会议场景看字幕。
- 想在本机保存文字记录、不希望音频上云的人。
- 愿意帮忙测试并反馈的开发者、听障社群、言语治疗/特殊教育从业者。

## 不适合谁

- 需要医疗级可靠性的人；本工具没有医疗认证。
- 需要实时、逐字、零延迟字幕的人；当前是短句级输出。
- 需要自动区分多个说话人的人；当前版本不提供。
- 想完全免安装、双击即用的人；当前 Windows 免安装版和 Android APK 不需要 Python，源码版需要。

## 直接下载（Windows 免安装版）

不想装 Python 的话，去 [Releases](https://github.com/hongzhou91/offline-caption/releases) 下载：

`OfflineCaption-v0.1.0-win64.zip`

解压后双击 `OfflineCaption.exe` 即可。**不要只把 exe 拖出来**：`_internal` 和 `models` 必须和 exe 放在同一个文件夹里。

压缩包内也附带 `使用说明.txt`、`LICENSE`、`MODEL_LICENSE` 和 `THIRD_PARTY_NOTICES.md`。

> Windows 可能弹出「Windows 已保护你的电脑 / 未知发布者」，因为当前 exe 没有代码签名。请先核对 Release 页面的 SHA-256；确认是从本项目下载后，再选择「更多信息 → 仍要运行」。如果不想承担这个风险，可以用源码版自己运行。

## 直接下载（Android v0.2.0 悬浮版）

华为 Mate70（HarmonyOS 4.x）可安装 Android APK：

- 下载：[OfflineCaption-v0.2.0-floating-android-arm64.apk](https://github.com/hongzhou91/offline-caption/releases/download/v0.2.0-floating/OfflineCaption-v0.2.0-floating-android-arm64.apk)
- 大小约 243 MB，arm64-v8a，Android 10+（minSdk 29）。
- 安装时需要允许「安装未知来源应用」；首次启动授予麦克风权限。
- 悬浮字幕需要允许「显示在其他应用上层/悬浮窗」；后台继续需要允许通知、后台活动，并关闭电池优化。
- 识别结果自动保存到手机 `下载/离线字幕/字幕_YYYYMMDD_HHMMSS.txt`。
- 运行时不联网、不保存 wav；模型已打进 APK。

Android 源码和构建说明见 [android/README.md](android/README.md)。

> Android APK 目前使用测试签名（debug key）构建，适合测试；正式发布前会换成独立 release 签名。v0.1.0 已在华为手机安装使用；v0.2.0 的悬浮窗和后台保活还需要真机验证。

![Android 测试界面](docs/screenshot_android.png)

## 快速开始（源码版）

### 环境

- Windows 10/11
- Python 3.10+（推荐 3.12）
- 一个可用的麦克风；会议场景建议外接桌面麦或领夹麦

### 安装

1. 安装 Python，安装时勾选 **Add Python to PATH**。
2. 下载本项目，双击 `setup.bat`。
   - 它会安装 `requirements.txt` 里的依赖。
   - 它会下载并解压 SenseVoice int8 模型和 Silero VAD 模型（首次约 166 MB）。
3. 双击 `run.bat` 启动。
4. 等右上角显示「离线模型已就绪」，选择麦克风，点击「开始字幕」。

如果启动失败，运行 `run_debug.bat` 看报错；日志在 `logs/app.log`。

### 使用

- **开始字幕**：新建一个 txt，开始采集。
- **停止**：把最后一段说完的话收尾后关闭文件。
- **清空**：只在未录音时可用。
- **打开保存文件夹**：打开 `transcripts` 目录。
- **麦克风**：选择本机麦克风或外接麦克风。
- 灰色「正在识别」是连续说话时的临时预览；停顿后进入正文。

每次开始都会新建 `transcripts/字幕_YYYYMMDD_HHMMSS.txt`，不会覆盖上一次记录。文件内容示例：

```text
# 离线字幕 · 2026-12-23 15:40:36

[15:40:45] 我们今天下午三点开会请大家准时参加。
[15:40:49] 请问您需要什么帮助。
[15:40:55] 这个项目预计下周完成有问题随时联系我。
# 结束 · 2026-12-23 15:40:56
```

## 功能

- 严格离线：运行时不访问网络，不调用云端接口。
- SenseVoice-Small int8 中文识别，`language=zh`，`use_itn=True`。
- Silero VAD 切句；静音约 0.35 秒收句。
- 连续说话每 6 秒主动切一段，避免十几秒才出一段。
- 深色大字体界面；实时正文 + 灰色预览。
- 后台持续：切换微信、最小化窗口都不中断；麦克风被其他程序短暂占用时自动重连（连续 30 秒无法恢复才停止并提示）。
- 界面默认不显示逐句时间戳；自动保存的 UTF-8 txt 每段仍带 `[HH:MM:SS]` 时间戳（可在个性化设置中打开界面时间戳）。
- 选择麦克风、保存目录；设置持久化。
- 不保存 wav；默认不保留原始音频。

## 个性化与长辈模式（面向听障与耳背长辈）

- **一键切换**：右上角「长辈模式 / 标准模式」。长辈模式自动用 36 号大字、高对比黑白配色、隐藏实时预览与次要工具栏，只保留「开始字幕 / 停止 / 模式切换 / 个性化设置」。
- **可调显示**：正文字号 19/28/36/48（上限 72）、三种主题（深色 / 高对比黑白 / 暖色护眼）、界面时间戳开关（txt 始终保留时间戳）、窗口总在最前。
- **多档案**：一人一档（如「妈妈·医院」「爸爸·在家」），各自的保存目录、麦克风、切句参数与纠正词库独立保存。
- **切句与词库**：静音收句时长 0.2~1.2 秒（长辈说话慢可调大）、最长切段 3~15 秒；纠正词库按「原词=目标词」或「原词→目标词」填写，用于修正人名、药名、方言常错词，纯本地规则、不训练模型。
- **配置包离线代配**：「个性化设置 → 导出当前档案」生成 `*.caption-profile.json`，子女可先在自己电脑配好，把文件发给父母后「导入配置包」一键装入；不联网、不上传。文件可能含健康相关词库，请只交给可信任的家人。
- 旧版 `settings.json` 会自动迁移到「默认」档案，原有麦克风和保存目录设置不会丢失。

## 已知限制

- 没有独立标点模型，只在每段末尾补「。」；长句中间可能缺逗号。
- 每 6 秒强制切段，可能切在词中间。
- VAD 起点偶尔漏掉句首 1 个字。
- 不做说话人分离；多人同时说话会合并。
- 远距离、噪声、口音、专业名词会明显影响准确率。
- 实时延迟约 0.5~2 秒；不是逐字实时。
- 不是医疗器械，不能用于安全关键场景。

## 反馈

欢迎听障人士、家人、老师和开发者试用后反馈。请在 GitHub 的 **Issues** 选择模板：

所有问题请在 GitHub Issues 提问，方便公开搜索、留存和让其他人也看到答案。

- **Bug report / 问题反馈**：安装、启动、麦克风、卡死、崩溃。
- **Accuracy report / 识别问题**：错字、漏字、切句、延迟。
- **Feature request / 功能建议**：新场景、新平台、新交互。

当前测试招募帖：[【招募】听障用户测试：Windows 离线字幕 v0.1.0](https://github.com/hongzhou91/offline-caption/issues/1)

反馈时请尽量提供：

- Windows 版本、应用版本；
- 麦克风（内置/外接型号）、距离、环境噪声；
- 使用场景（面对面 1~2 米、会议、电视/视频等）；
- 期望文本 vs 实际文本（只贴必要的一两句话）。

**请不要上传**：

- 真实他人的对话、姓名、电话、地址、身份证号等隐私信息；
- 未取得同意的录音；
- 完整会议录音或长段私人对话。

需要音频样例时，优先用自己复述的短句、合成音频，或只上传一小段并说明已获同意。

## 隐私

- 应用不联网、无遥测、无账号。
- 模型和 VAD 都在本机 `models` 目录；首次由 `setup.bat` 从上游下载。
- 识别文本保存在本机 `transcripts`；日志只记录技术信息（时长、音量、错误），不记录识别正文。
- 不保存 wav；如未来加入录音保存，会默认关闭并明确提示。
- GitHub Issues/Discussions 是公开的，请勿上传隐私内容。

## 开发

```powershell
python -m pip install -r requirements.txt
python scripts/download_models.py
python app.py
```

测试（档案与配置包测试无需模型/GUI，其余需要先下载模型）：

```powershell
python tests/test_profiles.py
python tests/smoke_asr.py
python tests/smoke_vad.py
python tests/smoke_pipeline.py
```

项目结构：

```text
app.py                       主程序（Tkinter）
setup.bat                    安装依赖 + 下载模型
run.bat / run_debug.bat      启动
scripts/download_models.py   下载模型
models/                      模型（不提交到 Git）
tests/                       离线冒烟测试
docs/                        截图
```

## 路线图

- Windows 免安装版已提供；后续考虑代码签名、安装包和自动更新。
- 加独立标点模型；改善长句可读性。
- 加句首缓冲/重叠；减少漏首字。
- 噪声场景、外接麦克风、会议场景专项测试。
- 华为 Mate70 HarmonyOS 4.x Android APK（Kotlin + sherpa-onnx）。
- iPhone 16（iOS 26 SpeechAnalyzer 或 sherpa-onnx）。
- 字幕眼镜：先做低成本验证版，识别仍由手机/电脑完成。

## 许可与第三方

- 本项目代码：MIT，见 `LICENSE`。
- **SenseVoice-Small 模型**：FunASR Model Open Source License Agreement v1.1，见 `MODEL_LICENSE`；版权归 Alibaba Group / FunAudioLLM。使用、复制、修改、分享时请保留出处、作者和相关模型名称。
- 该模型协议第 3 条写明「仅供参考和学习使用」；如果你计划商用，请先向权利人确认许可。
- **Silero VAD**：MIT，Silero Team。
- **sherpa-onnx**：Apache-2.0，k2-fsa。
- **sounddevice**：MIT；**NumPy**：BSD-3-Clause；**Python/Tkinter**：PSF；**ONNX Runtime**：MIT。
- 详见 `THIRD_PARTY_NOTICES.md`。

本项目与 Alibaba Group、FunAudioLLM、Silero、k2-fsa 等没有隶属或背书关系。

## English summary

Offline Caption is a Windows prototype that turns microphone speech into large Chinese captions locally. Audio never leaves the machine. It uses Silero VAD plus SenseVoice-Small int8 through sherpa-onnx, displays live captions, and appends timestamped UTF-8 text files.

This is **not a medical device** and must not be used for medical, emergency, or driving purposes. Captions can be wrong or delayed. The model is released under the FunASR Model Open Source License v1.1; see `MODEL_LICENSE`. Code is MIT.

Feedback from deaf and hard-of-hearing users is especially welcome. Please use GitHub Issues and do not upload private conversations or recordings of other people without consent.
