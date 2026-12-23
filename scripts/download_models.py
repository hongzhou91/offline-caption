"""Download and unpack the offline ASR and VAD models.

Run from the repository root:

    python scripts/download_models.py

No third-party Python packages are required. The script verifies SHA-256
before using a downloaded file.
"""

from __future__ import annotations

import hashlib
import sys
import tarfile
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"

SENSE_ARCHIVE_NAME = (
    "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09.tar.bz2"
)
SENSE_DIR_NAME = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
SENSE_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    + SENSE_ARCHIVE_NAME
)
SENSE_SHA256 = "7305F7905BFCF77FA0B39388A313F3DA35C68D971661A65475B56FB2162C8E63"

VAD_NAME = "silero_vad.onnx"
VAD_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    + VAD_NAME
)
VAD_SHA256 = "9E2449E1087496D8D4CABA907F23E0BD3F78D91FA552479BB9C23AC09CBB1FD6"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def download(url: str, dest: Path, expected_sha256: str) -> None:
    if dest.exists() and sha256(dest) == expected_sha256:
        print(f"[skip] {dest.name} already present and verified")
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(dest.name + ".part")
    print(f"[download] {url}")
    with urllib.request.urlopen(url) as response, temp.open("wb") as output:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        while True:
            block = response.read(1024 * 256)
            if not block:
                break
            output.write(block)
            received += len(block)
            if total:
                print(
                    f"\r  {received / 1024 / 1024:.1f} / "
                    f"{total / 1024 / 1024:.1f} MiB",
                    end="",
                    flush=True,
                )
    print()

    actual = sha256(temp)
    if actual != expected_sha256:
        temp.unlink(missing_ok=True)
        raise SystemExit(
            f"SHA-256 mismatch for {dest.name}\n"
            f"  expected {expected_sha256}\n"
            f"  actual   {actual}"
        )
    temp.replace(dest)
    print(f"[ok] {dest.name} verified")


def ensure_sense_voice() -> None:
    model_dir = MODELS / SENSE_DIR_NAME
    if (model_dir / "model.int8.onnx").exists() and (model_dir / "tokens.txt").exists():
        print(f"[skip] SenseVoice model already extracted: {model_dir}")
        return

    archive = MODELS / SENSE_ARCHIVE_NAME
    download(SENSE_URL, archive, SENSE_SHA256)
    print(f"[extract] {archive.name}")
    with tarfile.open(archive, "r:bz2") as tar:
        try:
            tar.extractall(MODELS, filter="data")
        except TypeError:
            # Python versions before 3.12 do not have the filter argument.
            tar.extractall(MODELS)

    if not (model_dir / "model.int8.onnx").exists():
        raise SystemExit(f"Extraction did not produce {model_dir / 'model.int8.onnx'}")
    print(f"[ok] SenseVoice model extracted: {model_dir}")


def ensure_vad() -> None:
    dest = MODELS / VAD_NAME
    download(VAD_URL, dest, VAD_SHA256)


def main() -> int:
    MODELS.mkdir(parents=True, exist_ok=True)
    print(f"Models directory: {MODELS}")
    ensure_sense_voice()
    ensure_vad()
    print()
    print("Done. Run `python app.py` or double-click run.bat.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(130)
