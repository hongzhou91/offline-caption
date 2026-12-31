# Changelog

## [0.2.0] - 2026-12-31

### Added

- Android floating caption overlay with a foreground service.
- Background microphone capture while switching apps; auto-reconnect when the mic is busy.
- Draggable overlay, collapsed/expanded layouts, font sizes, themes, and line-count settings.
- Windows profile/presets, personal replacement rules, and stream guard improvements.
- GitHub Actions workflow to build and publish the floating Android APK.

### Known issues

- Floating overlay and real-device background behavior are not yet verified on a physical Huawei phone.
- The APK still uses the test/debug signing key.

## [0.1.0] - 2026-12-23

### Added

- Windows Tkinter prototype for offline Chinese speech-to-caption.
- Silero VAD segmentation and SenseVoice-Small int8 recognition via sherpa-onnx.
- Microphone selection, live partial preview, timestamped UTF-8 txt output.
- Forced 6-second segment flush for long continuous speech.
- Model download script and development smoke tests.
- Privacy, security, contribution, support, and issue-template documentation.
- Windows portable build (PyInstaller onedir) with bundled runtime and models; release zip.
- Android arm64 APK with bundled SenseVoice/VAD models; saves txt to `Download/离线字幕`.

### Known issues

- No standalone punctuation model; only a period is appended to each segment.
- Forced 6-second split may cut in the middle of a word.
- VAD onset can drop the first character of a sentence.
- No speaker diarization; overlapping speech is merged.
- Accuracy drops with distance, background noise, accents, and domain terms.
- Not a medical device; not for safety-critical use.
- Android microphone capture is not yet verified on a physical Huawei device.
