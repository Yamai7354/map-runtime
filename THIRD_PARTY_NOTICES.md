# Third-Party Notices

MAP Runtime's core has no runtime dependencies. Optional integrations use packages under their own licenses:

| Package | Pinned/tested line | Declared license |
|---|---:|---|
| opencv-contrib-python | 4.x | Apache-2.0 |
| mss | 10.x | MIT |
| pyserial | 3.5 | BSD |
| sounddevice | 0.5.x | MIT |
| numpy | 1.26.x / 2.x | BSD-3-Clause |
| sherpa-onnx | 1.x | Apache-2.0 |
| onnxruntime | 1.x | MIT |
| faster-whisper | 1.x | MIT |
| torch | 2.6.0 CUDA 12.4 on Windows | BSD-3-Clause |
| torchaudio | 2.6.0 CUDA 12.4 on Windows | BSD-style |
| chatterbox-tts | 0.1.7 | MIT |
| setuptools | 75-80.x | MIT |

Transitive packages retain their own notices and license terms. Model checkpoints and user-supplied reference audio may have terms separate from the Python packages; redistributing those assets is outside the MAP source release.
