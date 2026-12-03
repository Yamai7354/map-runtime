# MAP Runtime

**Modular Attention and Perception Runtime** is a local-first runtime for connecting AI agents to live sensory streams, digital environments, and physical systems.

MAP turns independently replaceable sources into a synchronized, inspectable flow:

```text
sources -> sensory buffers -> perception -> attention -> normalized events
        -> correlation -> optional memory -> reasoning -> consumers
```

The reference implementation supports ReSpeaker XVF3800/XIAO hardware work by aligning camera,
microphone, terminal, serial, USB, and screen evidence on one canonical timeline.

## Architectural commitments

- Subsystems communicate through contracts, events, and references; no provider owns another provider.
- Raw media remains in a local sensory/media store. Events and optional memory adapters retain references and provenance.
- KGK is an optional memory/provenance adapter, never a runtime dependency.
- Cheap local observation runs first. Vision capture may be continuous, but VLM inference remains
  optional and event-triggered; no default VLM has been selected yet.
- Incoming speech uses one shared MAP route: CPU Silero VAD, local faster-whisper transcription,
  and normalized speech-state events for every subscribed agent.
- Speech synthesis is an optional output-provider boundary. `SpeechOutputLifecycle`
  publishes causal render/playback events around existing providers without
  copying prepared text or agent identity. A character runtime (CRS, which replaced APE) may supply expressive intent,
  but MAP never receives or infers character psychology.
- Permissions are declared per plugin. Terminal and device observation begin read-only.
- Docker is not required for local development.

## Current state

The complete revised M0-M14 plan is implemented:

- canonical event/evidence/provider contracts, lifecycle discovery, and health;
- source-filtered failure-isolated event transport, sessions, TOML configuration, and live health CLI;
- canonical clock, bounded/pinnable buffers, manual evidence windows, and filesystem media storage;
- a queryable SQLite operational event ledger with preservation-aware retention;
- real OpenCV camera, sounddevice microphone, serial, USB-serial device, terminal-tail, and screen sources.
- local perception, CPU Silero VAD, RTX 3060 faster-whisper transcription, attention, correlation,
  preservation, replay, KGK and MAR adapters;
- verified Chatterbox Turbo speech output, privacy-safe synthesis/playback
  lifecycle contracts, and ReSpeaker/XIAO end-to-end reference workflow;
- frozen plugin API v1, SDK scaffolds, capability enforcement, recovery tests, and release tooling;
- optional ElevenLabs speech output (`eleven_v4`) and transcription (Scribe v3) providers (`elevenlabs` extra, 2026-12-02);
- `map-bench-mcp`, a stdio MCP server exposing the Kasa EC60 bench camera to agents, plus a vision-agent launcher (`agent` extra, 2026-12-02). See [bench camera MCP](docs/BENCH_CAMERA_MCP.md).

The real Rocketfish camera milestone passes. Camera, microphone, COM5 serial, XIAO USB presence,
and screen capture have each run successfully on the reference machine. MAP-408 passed with synchronized
camera evidence, USB/serial loss and return, and live firmware recovery output. See [implementation status](docs/STATUS.md).

The character-runtime/MAP ownership boundary (written for APE, which was retired in November 2026 and replaced by CRS) and the Chatterbox Turbo adapter plan are documented in [APE integration](docs/integrations/ape.md) and [voice integration tickets](docs/tickets/VOICE.md).
The direct Turbo adapter and fixed-seed GPU acceptance result are documented in [Chatterbox integration](docs/integrations/chatterbox.md).
The complete physical reference workflow and real end-to-end result are documented in [ReSpeaker/XIAO reference](docs/reference/respeaker-xiao.md).

## Run MAP

For one-click Windows webcam capture, double-click `Start MAP Camera.cmd`.
See [camera launcher](docs/CAMERA_LAUNCHER.md) for stopping, storage, and troubleshooting.

Requires Python 3.12 and `uv`.

```powershell
uv run map-runtime demo
uv run pytest
```

Install optional real-source dependencies and run the hardware paths:

```powershell
uv sync --extra camera --extra sensors --extra speech-input --extra voice
uv run map-runtime camera-smoke --device-index 0
uv run map-runtime run examples/rocketfish.toml --seconds 30
uv run map-runtime run examples/rocketfish-microphone.toml --seconds 5
uv run map-runtime run examples/screen.toml --seconds 5
```

The demo remains as a narrow contract check; live acceptance uses configured real devices.
The repository-local, ignored `uv` cache keeps package extraction on the same drive as this Windows checkout.
The local Silero checkpoint belongs at `models/speech/silero_vad.onnx`; model weights remain ignored.

## Repository guide

```text
src/map_runtime/       runtime contracts and implementation
tests/                 acceptance-oriented tests
docs/ARCHITECTURE.md   system boundaries and invariants
docs/ROADMAP.md        M0-M9 milestone roadmap
docs/GETTING_STARTED.md setup and first session
docs/SDK.md            plugin API v1 and provider creation
docs/SECURITY.md       permissions and privacy review
docs/tickets/          implementation-ready work
docs/decisions/        architecture decision records
```
