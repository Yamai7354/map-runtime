# Implementation Status

## Additions after the M0-M14 plan — 2026-12-02

- `8c54d03`: `ElevenLabsSpeechProvider` renders `eleven_v4` speech as PCM-16 WAV for the existing
  sounddevice output; `ElevenLabsTranscriptionProvider` uses Scribe v3 and emits the same
  `speech.transcript` observations as faster-whisper. Optional `elevenlabs` extra; reads
  `ELEVENLABS_API_KEY` from the environment. Covered by `tests/test_elevenlabs.py` (mocked SDK).
- `1c864a9`: `map-bench-mcp` stdio MCP server for the Kasa EC60 bench camera (snapshot, zoom, burst,
  status; go2rtc RTSP with USB-webcam fallback) and `scripts/local_vision_agent.py`, which asks a cloud
  vision model by default with LM Studio as `--provider local`. Optional `agent` extra. See
  [bench camera MCP](BENCH_CAMERA_MCP.md).
- APE, the planned character consumer, was retired in November 2026 and replaced by CRS. CRS does not
  use MAP yet.
- The AUD-03 KGK adapter repair below, the camera launchers and `docs/CAMERA_LAUNCHER.md` are still
  uncommitted in this checkout as of 2026-12-03.

## AUD-03 knowledge-boundary repair — 2026-10-18

The KGK reference adapter now requires a host-issued namespace scope. Host setup durably registers
`map.<session_id>` before constructing the provider; scoped promotion/search/hydration preserve the
project boundary. A real persistent-KGK test verifies foreign-record exclusion, denied namespace
substitution, provenance retention and retrieval after reopen. This adapter work does not requalify
the historical device/provider results below. See [KGK setup](integrations/kgk.md).

Status against **MAP Runtime — Complete Revised Jira Plan for Codex**, verified 2026-09-16.

The 2026-09-19 speech-output lifecycle addition passed the full 84-test suite,
strict Mypy across 35 source files, scoped Ruff over `src`/`tests`, compilation,
lock validation, and source/wheel builds. Repository-wide Ruff also scans the
unrelated untracked `.tmp_resume_tailor/` workspace and reports two findings
there; MAP source and tests are clean.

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
- **MAP-501 through MAP-508:** OpenCV motion/frame/brightness/ROI change metrics, ROI sampling policies,
  ArUco and AprilTag-family marker tracking, a small-VLM observation contract, normalized compute
  governor, preserved attention-debt queue, a real CPU Silero VAD provider, shared speech-state events,
  and a real faster-whisper `large-v3-turbo` transcription provider on the RTX 3060.
- **MAP-601 through MAP-605:** ordered temporal correlation, immutable observation references,
  weighted confidence contributions, expectation/state-machine divergence, and event-triggered
  pre/post evidence preservation. Derived interpretations are explicitly labeled and never replace observations.
- **MAP-701 through MAP-704:** unified video/audio/terminal/serial/USB/observation/event timeline,
  synchronized moment lookup, local interactive replay HTML, evidence/confidence/correlation/provenance
  inspection, and normalized runtime health snapshots for plugin/provider/device views.
- **MAP-801 through MAP-806:** generic knowledge promotion/search contracts, reference KGK adapter,
  explicit event-to-knowledge conversion, raw-exhaust denial policy, complete MAP event/evidence/model
  provenance, and custom-provider replaceability. A real in-memory KGK v1.0 probe promoted and retrieved
  `XIAO --device_reset--> recovered` without writing a database or modifying the KGK checkout.
- **MAP-901 through MAP-904:** reasoning-consumer boundary, multimodal context assembly with health,
  uncertainty, missing streams, attention state, evidence and KGK results; real MAR adapter; and bounded
  evidence expansion by time window, ROI, or nearby sources. A real MAR 0.1 run consumed MAP context and
  returned a structured nearby-stream request without modifying MAR's dirty checkout.
- **MAP-1001 through MAP-1203 / VOICE-01 through VOICE-03:** versioned speech request/result,
  capability, expressive-intent, opaque profile, and resolved-identity contracts; deterministic CI
  provider; optional direct Chatterbox Turbo adapter; local WAV storage; and public output-provider
  seam. Turbo's ignored `exaggeration`, `cfg_weight`, and `min_p` controls are explicitly rejected.
  MAP remains agent-unaware and reports semantic intent dimensions that lack a measured Turbo mapping.
  `SpeechOutputLifecycle` now emits a privacy-safe, persisted causal chain for synthesis and local
  playback success, failure, and cancellation while returning exact completion event IDs. Physical
  playback is serialized, including an honest cancellation event for requests cancelled in the queue.
- **MAP-1301 through MAP-1305:** complete six-stream ReSpeaker/XIAO configuration, reset and firmware-flash
  state machines, ROI-based physical hardware observations, and an end-to-end retained-session processor
  covering correlation, evidence preservation, SQLite, KGK promotion, MAR review/expansion, and replay.
- **MAP-1401 through MAP-1406:** frozen plugin API v1, compatibility and permission enforcement, typed SDK
  scaffolds for every provider role, explicit disk/SQLite/corruption/provider failure handling, recovery tests,
  packaged type information, optional voice installation, security review, and complete setup/integration docs.
- **MAP-1407:** release tooling, source/wheel builds, tracked-file privacy scan, third-party notice review,
  and the Apache License 2.0 outbound license are complete. The release checker passes on the clean tree;
  tagging and publication remain explicit owner actions.

## Real-device evidence

- Rocketfish 2MP AF webcam discovered at index 0, opened at 640x480, captured JPEG evidence,
  wrote it to the filesystem MediaStore, found it by time window, released it, and reopened cleanly.
- The Rocketfish driver returned no nominal FPS, so MAP measured a live capture rate of about 4 FPS.
- Rocketfish microphone device 1 captured two one-second 16 kHz mono WAV chunks.
- XIAO appeared as USB VID `0x303A`, PID `0x1001`, serial device `COM5`; the read-only serial provider
  received live firmware status lines at 115200 baud.
- USB monitoring reported one matching present device, and local screen capture wrote a 1920x1080 frame.
- On 2026-09-19, Chatterbox Turbo 0.1.7 loaded on the RTX 3060 and generated a
  2.44-second, 24 kHz WAV through `MapOutputObservationBinding`.
  `SoundDeviceOutputProvider` completed blocking playback on Windows device 5
  (`Speakers (Realtek(R) Audio)`), all four lifecycle events reached a healthy
  Observer ledger, and the retained WAV hash matched its MAP media reference.
  This proves the real provider/driver/device call path, not microphone-captured
  acoustic output or ReSpeaker-specific playback.

## MAP-408 milestone

**MAP-408 passed** in session `session_1473eb9d2d454a9eb635f28afced6ad9` using a physical USB
unplug/replug, which the revised plan permits as a simple real physical action. The session recorded 41
camera frames and the following device sequence on one canonical clock:

1. serial disconnect at `08:12:38.032Z`;
2. USB disconnect at `08:12:38.195Z`;
3. serial reconnect at `08:12:45.729Z`;
4. USB return at `08:12:45.830Z`;
5. live firmware recovery output at `08:12:48.828Z`.

The first reconnect attempt also exposed and fixed an MAP-405 lifecycle defect: a serial provider that
started while its port was absent remained offline instead of entering its retry loop. Initial-unavailable
sources now recover without restarting MAP, and the behavior has a deterministic regression test.

Generated session evidence is intentionally ignored by Git under `sessions/`.

## Chatterbox Turbo milestone

The installed official `ResembleAI/chatterbox-turbo` checkpoint and `chatterbox-tts==0.1.7` package
were originally exercised directly on the RTX 2080 Ti. MAP's adapter generated and stored a 3.44-second WAV using
opaque profile `reference-default` and seed `41903`. A four-clip stability run measured the two fixed-seed
outputs at `0.999999999999797` cosine similarity using Chatterbox's own voice encoder, above the declared
`0.90` identity threshold; the two non-reset outputs measured `0.8793353087608383`. The fixed clips had
equal 2.68-second durations but different file hashes, confirming why identity tolerance—not byte identity—
is the correct gate. See [Chatterbox integration](integrations/chatterbox.md).

The consolidated audio route now uses CUDA PCI-bus ordering so device index `0` is the RTX 3060.
MAP's lock selects the CUDA 12.4 Torch wheels on Windows and pins Setuptools below 81 for the current
`resemble-perth` import contract. A fresh direct-provider smoke generated a 2.00-second WAV with seed
`41903` after the combined Silero/Whisper/Chatterbox environment was installed.

## Incoming speech milestone

- The copied Voice Lab Silero checkpoint loaded through `sherpa-onnx` and reported CPU execution.
- A live five-second Rocketfish microphone run kept the shared audio perception provider healthy and
  stored 0.25-second evidence chunks without blocking capture.
- A generated speech fixture produced Silero `started` and `ended` transitions.
- faster-whisper `large-v3-turbo` transcribed `MAP Audio Routing is ready.` exactly.
- The first Windows run exposed missing CUDA DLL discovery and exercised CPU/int8 recovery. After MAP
  added its Torch DLL directory before CTranslate2 initialization, the same test completed on
  `cuda:0`/FP16 without fallback.
- VLM selection is intentionally deferred; continuous camera capture does not require continuous VLM inference.

## MAP-1305 end-to-end milestone

**MAP-1305 passed** in session `session_45e0b91b74394affadb95a207abc4a9a`. A real XIAO USB
unplug/replug occurred while camera, microphone, serial, USB, terminal, and screen sources were healthy.
The session retained 554 source events across all six streams. MAP derived and pinned the reset episode,
promoted it through real in-memory KGK, sent assembled context through real MAR, fulfilled MAR's evidence
request with 23 events and 41 media records, and regenerated the 558-event replay. See the
[ReSpeaker/XIAO reference guide](reference/respeaker-xiao.md).
