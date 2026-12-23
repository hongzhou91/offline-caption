"""VAD + SenseVoice smoke test on a WAV file."""

from __future__ import annotations

import sys
import time
import wave
from pathlib import Path

import numpy as np
import sherpa_onnx


ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = (
    ROOT
    / "models"
    / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wav:
        sample_rate = wav.getframerate()
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0, sample_rate


def make_recognizer() -> sherpa_onnx.OfflineRecognizer:
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(MODEL_DIR / "model.int8.onnx"),
        tokens=str(MODEL_DIR / "tokens.txt"),
        num_threads=2,
        use_itn=True,
        language="zh",
    )


def make_vad() -> sherpa_onnx.VoiceActivityDetector:
    config = sherpa_onnx.VadModelConfig()
    config.sample_rate = 16000
    config.num_threads = 1
    config.provider = "cpu"
    config.debug = False
    config.silero_vad.model = str(ROOT / "models" / "silero_vad.onnx")
    config.silero_vad.threshold = 0.5
    config.silero_vad.min_silence_duration = 0.35
    config.silero_vad.min_speech_duration = 0.25
    config.silero_vad.max_speech_duration = 8.0
    config.silero_vad.window_size = 512
    if not config.validate():
        raise RuntimeError("Invalid VAD config")
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=30)


def transcribe(recognizer: sherpa_onnx.OfflineRecognizer, samples: np.ndarray) -> str:
    stream = recognizer.create_stream()
    stream.accept_waveform(16000, samples)
    recognizer.decode_stream(stream)
    return stream.result.text.strip()


def main() -> None:
    audio_path = Path(sys.argv[1]) if len(sys.argv) > 1 else MODEL_DIR / "test_wavs" / "zh.wav"
    samples, sample_rate = read_wav(audio_path)
    if sample_rate != 16000:
        raise ValueError("Expected 16 kHz audio")

    recognizer = make_recognizer()
    vad = make_vad()
    results: list[str] = []
    started = time.perf_counter()
    for start in range(0, len(samples), 512):
        vad.accept_waveform(samples[start : start + 512])
        while not vad.empty():
            segment = vad.front
            text = transcribe(recognizer, segment.samples)
            results.append(text)
            print(f"[{len(results)}] {text}")
            vad.pop()
    vad.flush()
    while not vad.empty():
        segment = vad.front
        text = transcribe(recognizer, segment.samples)
        results.append(text)
        print(f"[{len(results)}] {text}")
        vad.pop()
    print(f"elapsed={time.perf_counter() - started:.2f}s segments={len(results)}")


if __name__ == "__main__":
    main()
