"""Copy the large model files into the Android app assets directory.

Run from the repository root:

    python scripts/download_models.py
    python android/scripts/prepare_assets.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "models"
ASSETS = ROOT / "android" / "app" / "src" / "main" / "assets"

SENSE_DIR_NAME = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
SENSE_SRC = MODELS / SENSE_DIR_NAME
SENSE_DST = ASSETS / "sense-voice"


def copy_file(src: Path, dst: Path) -> None:
    if not src.exists():
        raise FileNotFoundError(f"Missing {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    print(f"[ok] {src.name} -> {dst}")


def main() -> int:
    try:
        copy_file(SENSE_SRC / "model.int8.onnx", SENSE_DST / "model.int8.onnx")
        copy_file(SENSE_SRC / "tokens.txt", SENSE_DST / "tokens.txt")
        copy_file(MODELS / "silero_vad.onnx", ASSETS / "silero_vad.onnx")
        copy_file(
            SENSE_SRC / "test_wavs" / "zh.wav",
            ASSETS / "test" / "zh.wav",
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print(
            "Run `python scripts/download_models.py` from the repository root first.",
            file=sys.stderr,
        )
        return 1

    print("Android assets ready.")
    print("Now run: cd android && .\\gradlew.bat assembleRelease")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
