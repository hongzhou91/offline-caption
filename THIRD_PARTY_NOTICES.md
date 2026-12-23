# Third-Party Notices

This project uses the following third-party software and models. Their licenses apply to their respective components; nothing here changes those licenses.

## Runtime and libraries

| Component | License | Source |
|---|---|---|
| sherpa-onnx | Apache-2.0 | https://github.com/k2-fsa/sherpa-onnx |
| ONNX Runtime | MIT | https://github.com/microsoft/onnxruntime |
| sounddevice | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio | MIT | https://github.com/PortAudio/portaudio |
| NumPy | BSD-3-Clause | https://github.com/numpy/numpy |
| Python | PSF License | https://www.python.org |
| Tkinter / Tcl / Tk | PSF-style / Tcl/Tk licenses | https://www.tcl.tk |

## Models

### SenseVoice-Small

- Author / copyright: Alibaba Group / FunAudioLLM.
- License: **FunASR Model Open Source License Agreement v1.1** — see `MODEL_LICENSE`.
- Upstream model: https://huggingface.co/FunAudioLLM/SenseVoiceSmall
- The specific sherpa-onnx int8 conversion used here is distributed in the k2-fsa/sherpa-onnx `asr-models` release. Its README states it was converted from:
  https://huggingface.co/ASLP-lab/WSYue-ASR/tree/main/sensevoice_small_yue
- When using, copying, modifying, or sharing the model, retain the source, author, and model-name attribution required by the FunASR model license.

### Silero VAD

- Author: Silero Team.
- License: MIT.
- Source: https://github.com/snakers4/silero-vad

## Model weights

Model weights are not committed to this repository. `scripts/download_models.py` downloads them from the upstream GitHub release and verifies SHA-256. If you redistribute the model, keep the license and attribution above.

## No affiliation

This project is not affiliated with, endorsed by, or sponsored by Alibaba Group, FunAudioLLM, ASLP-lab, Silero, k2-fsa, Microsoft, or the Python Software Foundation.
