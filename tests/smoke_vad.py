"""Minimal VAD smoke test using the bundled Chinese wav."""

from __future__ import annotations

import sys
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


def main() -> None:
    audio_path = Path(sys.argv[1]) if len(sys.argv) > 1 else MODEL_DIR / "test_wavs" / "zh.wav"
    samples, sample_rate = read_wav(audio_path)
    config = sherpa_onnx.VadModelConfig()
    config.sample_rate = sample_rate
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

    vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=30)
    segments = []
    for start in range(0, len(samples), 512):
        chunk = samples[start : start + 512]
        vad.accept_waveform(chunk)
        while not vad.empty():
            segment = vad.front
            segments.append(segment.samples.copy())
            print(
                f"segment: start={segment.start} n={len(segment.samples)} "
                f"duration={len(segment.samples) / sample_rate:.2f}s"
            )
            vad.pop()
    vad.flush()
    while not vad.empty():
        segment = vad.front
        segments.append(segment.samples.copy())
        print(
            f"tail: start={segment.start} n={len(segment.samples)} "
            f"duration={len(segment.samples) / sample_rate:.2f}s"
        )
        vad.pop()
    print(f"segments={len(segments)}")


if __name__ == "__main__":
    main()
