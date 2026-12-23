# Models

Model weights are **not committed** to this repository. They are large and have their own licenses.

Run from the repository root:

```powershell
python scripts/download_models.py
```

Files downloaded:

| File | Source | Archive size | SHA-256 |
|---|---|---:|---|
| `sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09.tar.bz2` | [sherpa-onnx releases](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) | 165,783,878 bytes | `7305F7905BFCF77FA0B39388A313F3DA35C68D971661A65475B56FB2162C8E63` |
| `silero_vad.onnx` | [sherpa-onnx releases](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) | 643,854 bytes | `9E2449E1087496D8D4CABA907F23E0BD3F78D91FA552479BB9C23AC09CBB1FD6` |

After extraction:

```text
models/
├─ silero_vad.onnx
└─ sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09/
   ├─ model.int8.onnx        (237,115,547 bytes)
   ├─ tokens.txt
   ├─ README.md
   └─ test_wavs/
```

## Licenses and attribution

- **SenseVoice-Small**: FunASR Model Open Source License Agreement v1.1; see [`../MODEL_LICENSE`](../MODEL_LICENSE). Copyright Alibaba Group / FunAudioLLM.
- The sherpa-onnx model directory README states that this conversion comes from [ASLP-lab/WSYue-ASR](https://huggingface.co/ASLP-lab/WSYue-ASR/tree/main/sensevoice_small_yue). Keep that attribution when redistributing.
- **Silero VAD**: MIT, Silero Team.
- **sherpa-onnx**: Apache-2.0, k2-fsa.

When using, copying, modifying, or sharing the SenseVoice model, keep the source, author, and model-name attribution required by the FunASR model license.
