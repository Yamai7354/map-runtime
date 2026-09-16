# APE Integration Boundary

- Status: agreed planning boundary
- Updated: 2026-09-16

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
| Playback through ReSpeaker/XIAO | MAP reference application | Consumer of synthesized local audio |

The word **attention** remains valid in MAP for sensory/compute allocation. APE uses **agent attention** for character relevance over an already structured event.

## Speech request boundary

VOICE-01 will finalize names and serialization, but the request must carry only technical rendering inputs:

- prepared text;
- opaque `voice_profile_id` or an explicitly allowed provider-native identity bundle;
- per-utterance `ExpressiveVoiceIntent`;
- optional validated provider overrides;
- session/request/correlation identifiers.

The request must not carry an agent ID, a `CharacterProfile`, personality prose, feelings, goals, beliefs, or relationship state. MAP does not translate character prose into voice settings.

The result must include:

- a local audio `MediaReference`;
- duration, format, and sample metadata;
- provider and checkpoint identity;
- resolved parameter values and seed;
- hashes/references for the configured voice prompt without copying the prompt into event payloads;
- warnings for unsupported intent dimensions or provider overrides.

## Chatterbox Turbo policy for the first adapter

The first concrete provider is the locally installed official `ResembleAI/chatterbox-turbo` checkpoint. Before implementation, VOICE-02 must verify the exact pinned local source/API rather than relying solely on this planning document.

The integration brief identifies these provider-native controls for verification:

- identity/sampling: `audio_prompt_path`, `seed_num`, `temperature`, `min_p`, `top_p`, and `repetition_penalty`;
- dynamic expressiveness: `exaggeration`;
- mixed identity/pacing tradeoff: `cfg_weight`;
- text-level paralinguistic syntax: `[cough]`, `[laugh]`, `[chuckle]`, and `[sigh]`.

Initial mapping policy:

1. APE maps each character to an opaque MAP voice-profile ID; it never asks MAP to select a character.
2. The adapter resolves that profile to a reference clip, a nonzero seed, and tuned sampling defaults.
3. Per-utterance intent may drive `exaggeration` after validation.
4. Hold `cfg_weight` in the technical voice profile initially because it trades off identity fidelity and pacing. Do not vary it dynamically until listening tests demonstrate a safe mapping.
5. APE prepares text pacing and chooses supported paralinguistic tags. MAP validates and renders them without inventing mannerisms.
6. `top_p` remains disabled/default unless the pinned provider verification or measured quality work justifies changing it; prefer a documented `min_p` policy.

The adapter is local-first, optional, and isolated from MAP Core. A missing model or GPU makes the provider offline/degraded without stopping observation, capture, or replay.

## Parallel-development handshake

APE can continue through personality and agent-attention work without waiting for the adapter. Before APE-3 voice rendering depends on MAP, both sides must freeze the VOICE-01 schema and share conformance fixtures. MAP may build VOICE-02 against those fixtures; it must not import APE or seed APE's character profiles.
