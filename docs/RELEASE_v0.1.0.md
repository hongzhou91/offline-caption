# 离线字幕 v0.1.0 — Windows 免安装版 + Android 测试版

首个公开测试版。面向听障人士的离线中文语音转字幕工具：麦克风采集 → 本地 VAD 切句 → SenseVoice 中文识别 → 大字显示 → 自动保存 UTF-8 txt。**运行时不联网，音频不上传。**

## 下载

- 文件：`OfflineCaption-v0.1.0-win64.zip`（约 203 MB）
- 解压后双击 `OfflineCaption.exe`。
- **不要只把 exe 拖出来**：`_internal` 和 `models` 必须和 exe 放在同一个文件夹。
- 压缩包内含 `使用说明.txt`、`LICENSE`、`MODEL_LICENSE`、`THIRD_PARTY_NOTICES.md`。

SHA-256（zip）：

```text
D945F26958CD726A9CA98120380E2D737AC6ABD75DD9084A4D4308EE0A72ABF8
```

## Android 测试版

- 文件：`OfflineCaption-v0.1.0-android-arm64.apk`（约 243 MB）
- 安装：允许「安装未知来源应用」，安装后首次启动授予麦克风权限。
- 结果保存到手机 `下载/离线字幕/字幕_YYYYMMDD_HHMMSS.txt`。
- 模型已打进 APK，不需要额外下载。
- 当前使用测试签名（debug key）构建；正式发布前会换成独立 release 签名。
- 只在 Android 模拟器上验证了模型加载、VAD+识别自检；**麦克风采集需要在华为手机上实测**。

SHA-256（apk）：

```text
07D4B26D0A084F945F7D9A61FEF2E8186C4B64F47EC79B05EACAA09338E16BF1
```

## 这个版本能做什么

- 严格离线：运行时不访问网络，不调用云端接口。
- 中文为主；先不做说话人分离。
- 麦克风采集、Silero VAD 切句、SenseVoice-Small int8 识别。
- 深色大字体界面；实时正文 + 灰色「正在识别」预览。
- 每次开始新建 txt，每段带 `[HH:MM:SS]` 时间戳。
- 连续说话每 6 秒主动切一段。
- 可选择麦克风和保存目录。
- Android 版支持麦克风采集、VAD+识别、自动保存 txt、分享文本。

## 已知限制

- 没有独立标点模型，只在每段末尾补「。」。
- 每 6 秒强制切段，可能切在词中间。
- VAD 起点偶尔漏掉句首 1 个字。
- 不做说话人分离；多人同时说话会合并。
- 远距离、噪声、口音、专业名词会明显影响准确率。
- 实时延迟约 0.5~2 秒，不是逐字实时。
- Android 版目前没有灰色临时预览，停顿后才显示整段文字。
- **不是医疗器械**，不能替代助听器或人工耳蜗；不能用于医疗、报警、驾驶等安全关键场景。

## Windows 提示「未知发布者」

当前 exe 没有代码签名，Windows SmartScreen 可能提示「Windows 已保护你的电脑」。请先核对上面的 SHA-256；确认从本项目下载后，再选择「更多信息 → 仍要运行」。如果不想承担这个风险，可以使用源码版自己运行。

## 隐私

- 应用不联网、无遥测、无账号。
- 不保存 wav；Windows 版文本保存在本机 `transcripts`，Android 版保存在 `下载/离线字幕`。
- 日志只记录技术信息，不记录识别正文。
- 请勿在 GitHub Issue 中上传真实他人的对话、未获同意的录音或完整会议录音。

## 反馈

请在 GitHub Issues 选择模板：

- Bug report / 问题反馈
- Accuracy report / 识别问题
- Feature request / 功能建议

请提供 Windows/Android 版本、设备型号、麦克风、距离、环境和期望/实际文本（只贴必要的一两句话）。
