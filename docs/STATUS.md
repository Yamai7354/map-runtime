# Implementation Status

Status against **MAP Runtime — Complete Revised Jira Plan for Codex**, verified 2026-09-16.

## Implemented

- **MAP-001 through MAP-006:** installable Python 3.12 package, Ruff and strict mypy configuration,
  canonical event/evidence contracts, replaceable provider protocols, golden-path defaults, and system boundaries.
- **MAP-101 through MAP-105:** publish/subscribe filtering and failure isolation, plugin discovery and full
  lifecycle, session manifests, validated TOML configuration with secret redaction, and real-provider health runs.
- **MAP-201 through MAP-206:** shared session clock, time/count/byte ring-buffer limits, pinning,
  filesystem media chunks and exact time-window lookup, structured text buffers, freeze-before-eviction,
  and configurable manual/shortcut mark windows.
- **MAP-301 through MAP-303:** SQLite operational event ledger, indexed filters for every required field,
  and session/day/size retention that preserves manually protected and pinned events.
- **MAP-401 through MAP-407:** camera, microphone, terminal-tail, serial, USB-serial state, and screen
  providers. Every provider is read-only or local-write-only according to its declared capabilities.

## Real-device evidence

- Rocketfish 2MP AF webcam discovered at index 0, opened at 640x480, captured JPEG evidence,
  wrote it to the filesystem MediaStore, found it by time window, released it, and reopened cleanly.
- The Rocketfish driver returned no nominal FPS, so MAP measured a live capture rate of about 4 FPS.
- Rocketfish microphone device 1 captured two one-second 16 kHz mono WAV chunks.
- XIAO appeared as USB VID `0x303A`, PID `0x1001`, serial device `COM5`; the read-only serial provider
  received live firmware status lines at 115200 baud.
- USB monitoring reported one matching present device, and local screen capture wrote a 1920x1080 frame.

## Current gate

**MAP-408 is not complete.** Session `session_99d9dc885469421e894edf9da3a023be` recorded 28 camera
frames, six COM5 status messages, and the initial USB-connected state on one canonical clock. It did not
record a USB disconnect/reconnect, re-enumeration, or serial boot sequence. The reset checkpoint must be
rerun interactively with one physical XIAO RESET press during the observation window. Do not proceed into
M5 until that physical-causality gate succeeds or the plan is explicitly changed.

Generated session evidence is intentionally ignored by Git under `sessions/`.
