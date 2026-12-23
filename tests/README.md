# Tests

These are offline smoke tests. They use the model's bundled `test_wavs/zh.wav` after `scripts/download_models.py` has populated `models/`.

```powershell
python tests/smoke_asr.py
python tests/smoke_vad.py
python tests/smoke_pipeline.py
```

- `smoke_asr.py`: model load and one-shot SenseVoice decode.
- `smoke_vad.py`: feed the test WAV through Silero VAD and print segments.
- `smoke_pipeline.py`: VAD + SenseVoice end-to-end.

Please do not add personal recordings, private conversations, or real meeting audio to this repository. Use synthetic TTS or the model's test WAVs.
