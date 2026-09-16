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
6. **Models are replaceable reviewers.** Cheap CV and deterministic parsers run continuously. A small VLM observes selectively. A large VLM reviews event windows on demand.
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

`Source`, `PerceptionProvider`, `AttentionProvider`, `MediaStore`, `MemoryProvider`, `ReasoningProvider`, and `Consumer` are replaceable interfaces. `PluginManifest` declares roles and capabilities. A planned optional `SpeechSynthesisProvider` follows the same rule: core defines the transport seam, while provider packages publish their real capability schemas.

## APE, MAR, and voice-output boundary

- **MAP reports what happened** and retains the evidence needed to verify it.
- **APE decides what it means for behavior** and produces agent-level relevance, affect, expression, prepared speech text, an expressive voice intent, and an opaque voice-profile selection.
- **MAR performs agent reasoning/execution** and is the intended concrete `ReasoningProvider` integration.
- **MAP's speech provider renders audio** from the supplied text, voice-profile reference, and intent. It returns a local media reference plus the exact provider configuration and provenance used.

MAP does not accept `agent_id`, `CharacterProfile`, feelings, personality traits, or relationship state in the synthesis contract. APE may map an agent to an opaque `voice_profile_id`; only the provider adapter resolves that ID to technical voice identity settings.

For Chatterbox Turbo, APE owns whether supported paralinguistic tags such as `[sigh]` or `[laugh]` belong in the prepared text. The MAP adapter validates/passes supported syntax but does not add character mannerisms. Provider-native sampling and identity settings remain explicit and auditable.

## ReSpeaker reference boundary

The XVF3800 performs microphone-array processing such as AEC, AGC, direction of arrival, VAD, beamforming, noise suppression, and de-reverberation. The XIAO ESP32-S3 supplies programmable device logic and connectivity. MAP observes and correlates the resulting audio, device, serial, USB, camera, screen, and terminal evidence; it does not pretend the hardware front end performs speech understanding.

The existing verified Voice Lab distinction must remain intact when the reference adapter is built: Conference monitoring/playback and the ASR auto-beam are different routes. M8 will integrate through public MAP contracts rather than importing device-specific behavior into core.

## Deferred intentionally

- M1: configuration loading, sessions, asynchronous bounded delivery, health, diagnostics, and failure isolation.
- M2: durable sensory catalog, ring buffers, real sources, time-window queries, and retention leases.
- M3: change detection, ROIs, local perception providers, VAD/transcription, and compute governor.
- M4: correlation, expectations/state machines, manual “mark that,” and freeze-before-eviction policy.
- M5+: replay UI, KGK, reasoning integration, Chatterbox Turbo output, ReSpeaker application, and public SDK.
