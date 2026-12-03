# MAP Runtime Roadmap v0.1

All planned milestones below are implemented and verified as of 2026-09-16. Current evidence and exact reference-session IDs live in [STATUS.md](STATUS.md).

| Milestone | Goal | Exit result |
|---|---|---|
| M0: Contracts & Skeleton | Define stable boundaries and prove one event path | Runtime starts; plugins register; synthetic source reaches synthetic consumer |
| M1: Runtime Core | Operate modules safely and visibly | Configured runtime has sessions, lifecycle, health, backpressure, diagnostics, and failure isolation |
| M2: Sensory Memory | Capture synchronized recent reality | A time-window query returns aligned camera, audio, terminal, serial, USB, and screen evidence |
| M3: Attention & Perception | Spend compute selectively | Cheap CV/parsers and a compute governor distinguish unchanged, changed, and likely-important states |
| M4: Events & Correlation | Turn streams into meaningful episodes | Correlation, expectations, evidence pinning, freeze-before-eviction, and manual “mark that” work |
| M5: Replay Workbench | Make sessions inspectable | A local timeline UI replays streams, observations, events, expectations, and provenance |
| M6: KGK Memory | Add optional durable knowledge | KGK adapter stores episodic/semantic records without becoming a core dependency |
| M7: Reasoning Integration | Connect external reasoning without absorbing it | MAR-backed reasoning consumers and selective model reviewers inspect evidence through versioned contracts |
| M8: ReSpeaker Reference Build | Prove MAP on real hardware | XVF3800/XIAO workflow correlates evidence and renders local speech through the Chatterbox Turbo adapter |
| M9: SDK & Release | Make MAP reusable | Versioned contracts, plugin tooling, samples, docs, migration policy, and release packaging exist |

## Cross-project voice integration track

Voice output is a parallel integration track rather than a new MAP intelligence layer:

```text
APE character profile + moment
  -> APE ExpressiveVoiceIntent + opaque voice_profile_id + prepared text
  -> MAP SpeechSynthesisProvider contract
  -> Chatterbox Turbo adapter
  -> local audio MediaReference + synthesis provenance
  -> ReSpeaker/playback consumer
```

- **VOICE-01, before APE-3 integration:** define the optional synthesis request/result, capability-schema, voice-profile reference, and expressive-intent seam.
- **VOICE-02, before the M8 exit gate:** implement and empirically verify the local Chatterbox Turbo adapter.
- **VOICE-03, during M8:** prove APE/MAR interoperability through the public contract without importing APE into MAP Core.

APE was retired in November 2026 and replaced by CRS, which currently calls ElevenLabs directly and has no MAP integration. The APE steps above are historical; a future CRS-to-MAP voice link would reuse the same contract.

The detailed dependencies and acceptance tests live in [VOICE.md](tickets/VOICE.md). The ownership boundary lives in [ape.md](integrations/ape.md).

## Sequencing rules

- M0 contracts may evolve while the repository is private, but every breaking change must update tests and the schema version.
- M1 must establish lifecycle and failure boundaries before M2 adds hardware and high-rate streams.
- M2 must retain original evidence and provenance before M3 adds interpretations.
- M3's small observer never becomes the sole authority; M7 can review the original retained evidence.
- M4 provides the pin/freeze policy used by M5 replay and M6 memory.
- M7 integrates external reasoning; MAR is the intended concrete `ReasoningProvider`. MAP does not acquire agent reasoning or personality logic.
- VOICE-01 must stabilize before APE-3 depends on its request shape. It remains an optional provider contract, not a core TTS dependency.
- M8 consumes the SDK surfaces proven by M0-M7 and delivers VOICE-02/03; ReSpeaker- and Chatterbox-specific code does not leak into core.
- M9 begins only after the reference build exposes real extension and compatibility needs.
