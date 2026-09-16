# Voice Integration Tickets

These tickets add speech output without turning MAP into a personality or agent runtime.

## Dependency map

```text
M0-05 -----> VOICE-01 ---------------------> VOICE-03 -----> M8 gate
                 |                              ^
M1-01 -----------+                              |
                 v                              |
M2-01 --------> VOICE-02 -----------------------+
```

VOICE-01 is the cross-project schema freeze required before APE-3 depends on MAP. VOICE-02 may start once MAP has configuration/session support and a media store. VOICE-03 is the boundary proof within the ReSpeaker reference build.

## VOICE-01 — Optional speech-synthesis contract

**Depends on:** M0-05 and M1-01

**Deliverables:**

- optional `SpeechSynthesisProvider` interface;
- versioned `SpeechSynthesisRequest` and `SynthesisResult`;
- opaque `VoiceProfileReference`;
- jointly frozen `ExpressiveVoiceIntent` semantic vocabulary;
- provider capability schema for native parameters, supported text syntax, limits, units, defaults, and override policy;
- serialization fixtures shared with APE/MAR without adding either package as a dependency.

**Acceptance tests:**

- A generic request with text only can select the configured default voice and produce a valid result.
- The request contains no `agent_id`, `CharacterProfile`, personality, affect history, belief, goal, or relationship field.
- Unknown intent dimensions and native parameters are rejected or reported explicitly; none are silently ignored.
- A provider can describe controls that do not map cleanly onto generic concepts.
- The result references local audio and records provider/checkpoint/version, resolved parameters, seed, duration, format, request ID, and evidence/provenance.
- Contract fixtures round-trip identically in MAP and the APE/MAR client test harness.

## VOICE-02 — Chatterbox Turbo provider adapter

**Depends on:** VOICE-01, M2-01, M1 lifecycle/health support

**Deliverables:**

- optional local adapter for the pinned official `ResembleAI/chatterbox-turbo` installation;
- adapter-owned configuration mapping opaque voice-profile IDs to local prompt references and technical defaults;
- published native capability schema;
- mapper from the frozen expressive intent to supported Chatterbox behavior;
- local audio output through `MediaStore` with synthesis provenance;
- readiness, health, cancellation, timeout, and resource-release behavior;
- deterministic fixture/fake for CI and opt-in GPU listening tests.

**Acceptance tests:**

- Inspect the pinned local provider source and record the exact callable signature, checkpoint identity, defaults, accepted ranges, and supported paralinguistic tags before coding the mapper.
- Verify empirically whether a fixed nonzero `seed_num` stabilizes Turbo output; define and document an audio-comparison tolerance rather than requiring byte identity.
- Three opaque voice-profile fixtures resolve to three distinct reference clips without the adapter receiving an agent or character ID.
- Repeated synthesis with one fixed profile remains within the documented identity-stability threshold; seed `0` behavior is measured and documented.
- Per-utterance intent can vary `exaggeration` within verified bounds while identity settings remain fixed.
- `cfg_weight` remains profile-controlled initially; any dynamic mapping requires a separate measured decision because the control affects both identity fidelity and pacing.
- Supported paralinguistic tags pass through prepared text; the adapter never inserts a mannerism on its own.
- Unsupported tags/parameters produce explicit validation feedback.
- Output audio is local and includes a media reference, checksum, duration/format metadata, resolved settings, seed, model identity, and prompt-reference hash.
- Missing model/GPU or synthesis failure changes only this provider's health and does not stop MAP capture, buffering, replay, or other consumers.
- No network call or Docker service is required for the local provider path.

## VOICE-03 — APE/MAR/ReSpeaker conformance proof

**Depends on:** VOICE-01, VOICE-02, M8 playback consumer

**Deliverables:** cross-project fixture exchange, synthetic APE-style caller, MAR-facing invocation example, and ReSpeaker playback path using the public MAP interfaces only.

**Acceptance tests:**

- A synthetic caller submits prepared text, an opaque voice profile, and per-utterance intent; it receives playable local audio and full provenance.
- Changing the opaque voice profile changes vocal identity without changing MAP's knowledge of any agent.
- Changing expressive intent changes only provider-supported dynamic behavior and leaves the configured identity bundle intact.
- A prepared `[sigh]` or `[laugh]` example is rendered when supported, while a no-tag request receives no invented mannerism.
- The integration imports neither APE domain models into MAP nor MAP internals into APE/MAR.
- ReSpeaker playback timing uses measured PCM duration and reports start/end against the canonical session clock.

## Explicit non-goals

- MAP does not interpret `CharacterProfile.voice` prose.
- MAP does not decide emotion, urgency, relevance, or who should speak.
- MAP does not persist APE personality state in sensory memory.
- APE does not own model loading, waveform generation, audio storage, or device playback.
- Chatterbox is the first adapter, not a hidden mandatory dependency of MAP Core.
