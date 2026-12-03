# APE Integration Boundary

- Status: agreed planning boundary; **APE retired**
- Updated: 2026-09-16 (status note 2026-12-03)

> **APE is no longer active.** The Agent Personality Engine's multi-agent design was retired in
> November 2026 and its repo became **CRS** (Character Runtime and Staging, `E:\ai\crs`), which runs
> the characters Ruoxi and Meiling on MAR and KGK. As of 2026-12-03 CRS does **not** integrate with
> MAP: it has no MAP adapter, calls ElevenLabs directly for voice, and its old `ape.map_adapter`
> boundary was removed with the multi-agent code. The boundary below still describes how a character
> runtime should meet MAP; read "APE" as "the character runtime (now CRS)". Ticket names such as APE-3
> are historical.

## Ownership in one sentence

MAP owns observable reality and synthesis mechanics; APE owns character meaning and expression; MAR owns agent reasoning and execution; KGK is a shared durable substrate reached through adapters rather than a MAP Core dependency.

## No-overlap table

| Concern | Owner | MAP-facing form |
|---|---|---|
| Raw camera, microphone, terminal, serial, USB, and screen capture | MAP | Sources and media references |
| Canonical clock, rolling sensory buffers, correlation, and replay evidence | MAP | Events, episodes, and evidence windows |
| Sensory/compute attention over raw streams | MAP | Sampling and review policy |
| Agent relevance after an event exists | APE (`agent attention`) | APE consumes a structured event |
| Personality, affect, interpretation, urgency, and expression choice | APE | Not represented inside MAP |
| Agent reasoning and execution | MAR | Concrete external `ReasoningProvider` |
| Durable knowledge graph | KGK | Optional MAP memory/provenance adapter; direct domain client for APE |
| Speech synthesis mechanics | MAP provider plugin | Request to audio `MediaReference` |
| Character-to-voice assignment and per-moment vocal intent | APE | Opaque voice profile plus `ExpressiveVoiceIntent` |
| Playback through ReSpeaker/XIAO | MAP reference application | `SpeechOutputLifecycle` drives the output provider and emits source-owned proof events |

The word **attention** remains valid in MAP for sensory/compute allocation. APE uses **agent attention** for character relevance over an already structured event.

## Speech request boundary

VOICE-01 will finalize names and serialization, but the request must carry only technical rendering inputs:

- prepared text;
- opaque `voice_profile_id` or an explicitly allowed provider-native identity bundle;
- per-utterance `ExpressiveVoiceIntent`;
- optional validated provider overrides;
- session/request/correlation identifiers.

The request must not carry an agent ID, a `CharacterProfile`, personality prose, feelings, goals, beliefs, or relationship state. MAP does not translate character prose into voice settings.

The composition host may supply a MAP causation ID and must propagate the
request/session/correlation identity. MAP's lifecycle events never add the APE
agent ID or copy the prepared text. Cross-system agent/run association belongs
in the Event Observer adapter context, not the MAP envelope.

The result must include:

- a local audio `MediaReference`;
- duration, format, and sample metadata;
- provider and checkpoint identity;
- resolved parameter values and seed;
- hashes/references for the configured voice prompt without copying the prompt into event payloads;
- warnings for unsupported intent dimensions or provider overrides.

## Chatterbox Turbo policy for the first adapter

The first concrete provider is the locally installed official `ResembleAI/chatterbox-turbo` checkpoint. Before implementation, VOICE-02 must verify the exact pinned local source/API rather than relying solely on this planning document.

Pinned source inspection completed against `chatterbox-tts==0.1.7`. The Turbo-specific controls are:

- identity/sampling: `audio_prompt_path`, adapter-level `seed_num`, `temperature`, `top_p`, `top_k`, `repetition_penalty`, and `norm_loudness`;
- text-level paralinguistic syntax: `[cough]`, `[laugh]`, `[chuckle]`, and `[sigh]`.

Turbo 0.1.7 accepts `exaggeration`, `cfg_weight`, and `min_p` in its Python signature only for compatibility, then explicitly warns that all three are ignored. MAP rejects those controls rather than silently pretending to apply them. `seed_num` is implemented at the adapter boundary by seeding Python, NumPy, and PyTorch immediately before the serialized generation call, matching the official Turbo demo.

Initial mapping policy:

1. APE maps each character to an opaque MAP voice-profile ID; it never asks MAP to select a character.
2. The adapter resolves that profile to a reference clip, a nonzero seed, and tuned sampling defaults.
3. APE prepares text pacing and chooses supported paralinguistic tags. MAP validates and renders them without inventing mannerisms.
4. Semantic intent dimensions without a measured Turbo mapping produce explicit warnings and do not mutate sampling controls.
5. Provider sampling overrides are range-checked; the seed and reference remain profile-controlled identity settings.

The adapter is local-first, optional, and isolated from MAP Core. A missing model or GPU makes the provider offline/degraded without stopping observation, capture, or replay.

## Parallel-development handshake

APE can continue through personality and agent-attention work without waiting for the adapter. Before APE-3 voice rendering depends on MAP, both sides must freeze the VOICE-01 schema and share conformance fixtures. MAP may build VOICE-02 against those fixtures; it must not import APE or seed APE's character profiles.
