"""Minimal offline ASR smoke test for the SenseVoice int8 model."""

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
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError("Only 16-bit mono WAV is supported")
        sample_rate = wav.getframerate()
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0, sample_rate


def main() -> int:
    audio_path = Path(sys.argv[1]) if len(sys.argv) > 1 else MODEL_DIR / "test_wavs" / "zh.wav"
    samples, sample_rate = read_wav(audio_path)
    if sample_rate != 16000:
        raise ValueError(f"Expected 16 kHz audio, got {sample_rate}")

    print(f"audio: {audio_path}")
    print(f"duration: {len(samples) / sample_rate:.2f}s")

    started = time.perf_counter()
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(MODEL_DIR / "model.int8.onnx"),
        tokens=str(MODEL_DIR / "tokens.txt"),
        num_threads=2,
        use_itn=True,
        language="zh",
    )
    print(f"model loaded in {time.perf_counter() - started:.2f}s")

    started = time.perf_counter()
    stream = recognizer.create_stream()
    stream.accept_waveform(sample_rate, samples)
    recognizer.decode_stream(stream)
    elapsed = time.perf_counter() - started
    print(f"decode time: {elapsed:.2f}s")
    print(f"text: {stream.result.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
