# MAP Runtime Architecture

## Purpose

MAP Runtime closes the context gap between an AI collaborator and a physical or digital workspace. It synchronizes raw sensory evidence and structured observations without coupling the runtime to any particular camera, model, memory system, or agent.

## Canonical flow

```text
Sources
  -> synchronized sensory buffers
  -> perception
  -> attention
  -> normalized events
  -> correlation
  -> optional memory
  -> reasoning
  -> consumers / agents
```

Every arrow is a contract boundary. Components exchange immutable values, events, and evidence references. No provider reaches into another provider's internal state.

## Non-negotiable invariants

1. **One timeline.** Camera, microphone, terminal, serial, USB, and screen records carry a canonical host wall clock paired with a monotonic timestamp.
2. **Raw evidence stays raw.** Video, audio, and screenshots live in a sensory/media store. Events and memory contain references, checksums, time ranges, and derived interpretations.
3. **Provenance survives derivation.** Observations and events can point back to the exact evidence windows used to produce them.
4. **Local-first by default.** Capture, buffering, cheap change detection, and storage work offline. Sending media or derived content over a network is an explicit capability.
5. **Memory is optional.** The runtime works with no durable memory provider. KGK can implement `MemoryProvider`; it is not imported by core.
6. **Models are replaceable reviewers.** Cheap CV and deterministic parsers may run continuously.
   VLM inference is optional and selective; MAP does not currently prescribe a default VLM.
7. **Permissions are scoped.** Plugins declare requested capabilities. Initial terminal, serial, USB, screen, camera, and microphone sources observe only. Shell execution is a separate capability and is outside M0-M2.
8. **Failure is visible and contained.** M1 adds health states (`healthy`, `degraded`, `offline`, `busy`), structured diagnostics, and per-plugin failure isolation.
9. **Retention is policy, not meaning.** Ring-buffer eviction never silently promotes an interpretation to truth. Later freeze-before-eviction and manual “mark that” flows preserve evidence windows with explicit provenance.
10. **Synthesis is mechanics, not personality.** An optional speech provider renders a fully specified request. MAP never decides who cares, how an agent feels, which character is speaking, or which mannerism is appropriate.

## Contract layers

### Evidence layer

`TimelinePoint`, `TimeRange`, `MediaReference`, `EvidenceReference`, and `RegionOfInterest` identify when and where something was captured. The event payload never embeds raw media.

### Interpretation layer

`Observation` is a provider's bounded interpretation of evidence. `EventEnvelope` is the normalized transport record. `Episode` groups correlated events without erasing their source records.

### Provider layer

`SourceProvider`, `PerceptionProvider`, `AttentionProvider`, `MediaStore`, `EventStore`, `KnowledgeProvider`, `ReasoningProvider`, `Consumer`, `OutputProvider`, and `SpeechSynthesisProvider` are replaceable interfaces. `PluginManifest` declares roles, capabilities, and plugin API version. Core defines the transport seams while provider packages publish their real capability schemas.

## Character runtime, MAR, and voice-output boundary

This boundary was written for APE. APE was retired in November 2026 and replaced by CRS (`E:\ai\crs`), which does not yet connect to MAP. "APE" below means the character runtime.

- **MAP reports what happened** and retains the evidence needed to verify it.
- **APE decides what it means for behavior** and produces agent-level relevance, affect, expression, prepared speech text, an expressive voice intent, and an opaque voice-profile selection.
- **MAR performs agent reasoning/execution** and is the intended concrete `ReasoningProvider` integration.
- **MAP's speech provider renders audio** from the supplied text, voice-profile reference, and intent. It returns a local media reference plus the exact provider configuration and provenance used.

MAP does not accept `agent_id`, `CharacterProfile`, feelings, personality traits, or relationship state in the synthesis contract. APE may map an agent to an opaque `voice_profile_id`; only the provider adapter resolves that ID to technical voice identity settings.

For Chatterbox Turbo, APE owns whether supported paralinguistic tags such as `[sigh]` or `[laugh]` belong in the prepared text. The MAP adapter validates/passes supported syntax but does not add character mannerisms. Provider-native sampling and identity settings remain explicit and auditable.

`SpeechOutputLifecycle` is MAP's source-owned render/playback evidence seam. It
wraps an existing `SpeechSynthesisProvider`, `MediaStore`, and `OutputProvider`
without changing those protocols. It emits synthesis and playback
started/completed/failed/cancelled events with one MAP clock and an explicit
causation chain. Events contain request/provider/output IDs, technical audio
metadata, checksums, and media references—not prepared text, voice-profile ID,
request metadata, audio bytes, agent identity, or exception messages. Equal
platform clock readings are advanced by one nanosecond inside this source so
SQLite replay cannot reorder its causal chain by random event ID.
Physical playback is serialized. A request cancelled while waiting for the
output device records `playback.cancelled` at the queue stage without claiming
that playback started.

## ReSpeaker reference boundary

The XVF3800 performs microphone-array processing such as AEC, AGC, direction of arrival, VAD, beamforming, noise suppression, and de-reverberation. The XIAO ESP32-S3 supplies programmable device logic and connectivity. MAP observes and correlates the resulting audio, device, serial, USB, camera, screen, and terminal evidence; it does not pretend the hardware front end performs speech understanding.

The verified Voice Lab distinction remains intact: Conference monitoring/playback and the ASR
auto-beam are different routes. Incoming 16 kHz mono ASR audio is processed by Silero on CPU.
MAP publishes `map.speech.started` and `map.speech.ended` as the shared speaking-state authority,
then publishes `map.speech.transcript` after faster-whisper completes. Agents subscribe to these
events; they do not run independent VAD instances.

The reference inference placement is:

- Silero VAD on CPU through `sherpa-onnx`;
- faster-whisper `large-v3-turbo` on the RTX 3060 with explicit CUDA ordering and CPU/int8 recovery;
- Chatterbox Turbo on the RTX 3060;
- the existing large reasoning model remains isolated on the RTX 2080 Ti.

Vision capture and vision inference remain separate decisions. Camera buffering can run continuously
without keeping a VLM loaded; a future VLM provider can inspect selected frames or retained event
windows through the existing `SmallVlmProvider` contract.

## Public extension boundary

Plugin API v1 is frozen. Compatibility checks reject mismatched providers before lifecycle startup, and the default permission policy denies active network or shell capabilities without explicit grants. See [Plugin SDK](SDK.md) and [Security](SECURITY.md).
