# Third-party components

Tapo C200 Control is MIT-licensed (see LICENSE). Release packages also contain:

| Component | License | Notes |
|---|---|---|
| FFmpeg (`bin/ffmpeg`, `bin\ffmpeg.exe` on Windows) | LGPL-2.1-or-later | Minimal build made by `packaging/build-ffmpeg.sh` from the official source release (https://ffmpeg.org/releases/); a separate program the app runs, which can be replaced by another build. License text: `ffmpeg-COPYING.LGPLv2.1` (Linux) or `ffmpeg/COPYING.LGPLv2.1` (Windows, macOS). The Windows build contains the mingw-w64 runtime (permissive licenses, https://www.mingw-w64.org). |
| YAMNet model (`yamnet.tflite`) | Apache-2.0 | Google, https://www.kaggle.com/models/google/yamnet |
| Qt 6 / PySide6 | LGPL-3.0 | https://www.qt.io, https://pypi.org/project/PySide6/ |
| Python | PSF License | https://www.python.org |
| LiteRT (ai-edge-litert) | Apache-2.0 | https://pypi.org/project/ai-edge-litert/ |
| NumPy | BSD-3-Clause | https://numpy.org |
| pytapo | MIT | https://github.com/JurajNyiri/pytapo |
| requests, keyring | Apache-2.0 / MIT | https://pypi.org |
