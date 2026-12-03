# Getting Started

MAP Runtime requires Python 3.12 and works without Docker or a network service.

## Install and verify

```powershell
uv sync
uv run pytest
uv run map-runtime demo
```

Install only the hardware capabilities you need:

```powershell
uv sync --extra camera --extra sensors --extra speech-input --extra voice
```

The voice extra uses the CUDA 12.4 PyTorch index on Windows so Chatterbox cannot silently install a
CPU-only Torch wheel. The speech-input extra installs CPU Silero and faster-whisper.

Copy the already-approved Silero checkpoint into MAP's ignored local model directory:

```powershell
New-Item -ItemType Directory -Force models\speech
Copy-Item E:\ai\respeaker-voice-lab\models\speaker\silero_vad.onnx models\speech\silero_vad.onnx
```

`examples/rocketfish-microphone.toml` enables the shared audio pipeline. On the reference machine,
`CUDA_DEVICE_ORDER=PCI_BUS_ID` makes CUDA index `0` the RTX 3060. For the strongest routing guarantee,
use a machine-local config and set `cuda_visible_devices` to that GPU's NVML UUID.

## Real sources

Run the Rocketfish camera checkpoint:

```powershell
uv run map-runtime camera-smoke --device-index 0
```

Run a complete local session after adjusting device indices, COM port, and the terminal-tail path in the configuration:

```powershell
uv run map-runtime run examples/respeaker-xiao.toml --seconds 30
```

Every run creates `sessions/<session-id>/session.json`, `events.sqlite3`, and local media. Build an inspectable replay with:

```powershell
uv run map-runtime replay sessions/<session-id>
```

The audio route emits `map.speech.started`, `map.speech.ended`, and `map.speech.transcript` for any
number of agent consumers. Validate the real models against a 16 kHz mono PCM16 WAV with:

```powershell
uv run python examples/validate_audio_input.py path\to\speech-16k.wav
```

## Storage model

- `FilesystemMediaStore` keeps raw media local, content-addressed, and checksum-verified.
- `SQLiteEventStore` keeps normalized operational events and provenance; it is not semantic memory.
- KGK receives only policy-approved meaningful interpretations.
- MAR receives a bounded context bundle and may request additional evidence through MAP's read-only expander.

## Integration guides

- [Architecture](ARCHITECTURE.md)
- [Plugin SDK](SDK.md)
- [KGK](integrations/kgk.md)
- [MAR](integrations/mar.md)
- [Character-runtime boundary (written for APE, now CRS)](integrations/ape.md)
- [Chatterbox Turbo](integrations/chatterbox.md)
- [ReSpeaker/XIAO](reference/respeaker-xiao.md)
- [Security](SECURITY.md)
