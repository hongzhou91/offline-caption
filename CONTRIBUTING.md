# 贡献指南

感谢你愿意帮助听障人士把字幕做得更可靠。

## 在开始之前

- 这是一个**非医疗器械**项目；不要添加“治疗听力”“替代助听器”等医疗宣称。
- 请尊重听障社群，使用「听障人士」「听力障碍者」等表述；不要使用贬损词汇。
- 不要在仓库、Issue、PR 中上传真实他人的对话、录音、姓名、联系方式等隐私信息。
- 不要提交模型权重、日志、transcripts、个人测试截图/音频。

## 开发环境

```powershell
git clone <your-fork-url>
cd offline-caption
python -m pip install -r requirements.txt
python scripts/download_models.py
python app.py
```

要求 Windows 10/11、Python 3.10+（推荐 3.12）。

## 测试

```powershell
python tests/smoke_asr.py
python tests/smoke_vad.py
python tests/smoke_pipeline.py
```

这些测试使用模型自带的 `test_wavs/zh.wav`。不要用私人录音做测试样例。

## 代码风格

- 保持 `app.py` 可以在 Windows 上直接运行。
- UI 以可读性优先：大字体、高对比、尽量减少操作步骤。
- 不要引入云端识别、遥测或账号系统。
- 新增依赖前先讨论许可和离线可用性。
- 修改模型/第三方代码时保留其许可和署名。

## 提交 PR

- 说明改动目的、测试方式和影响范围。
- 小步提交，避免一次改动过大。
- 如果改动行为，请更新 `README.md` 和 `CHANGELOG.md`。
- 如果涉及模型/许可，请更新 `THIRD_PARTY_NOTICES.md` 或 `MODEL_LICENSE`。
- 确认没有提交 `models/`、`logs/`、`transcripts/`、`settings.json`、个人音频或截图。

## 特别欢迎的贡献

- 听障人士的真实使用反馈（文字描述即可）；
- 外接麦克风、会议、噪声场景测试；
- 标点模型、句首缓冲、延迟优化；
- Windows 免安装 exe 打包；
- 英文文档和国际化；
- 华为 HarmonyOS 4.x、iPhone、字幕眼镜方向的实现。
