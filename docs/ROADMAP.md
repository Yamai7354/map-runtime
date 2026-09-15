# MAP Runtime Roadmap v0.1

| Milestone | Goal | Exit result |
|---|---|---|
| M0: Contracts & Skeleton | Define stable boundaries and prove one event path | Runtime starts; plugins register; synthetic source reaches synthetic consumer |
| M1: Runtime Core | Operate modules safely and visibly | Configured runtime has sessions, lifecycle, health, backpressure, diagnostics, and failure isolation |
| M2: Sensory Memory | Capture synchronized recent reality | A time-window query returns aligned camera, audio, terminal, serial, USB, and screen evidence |
| M3: Attention & Perception | Spend compute selectively | Cheap CV/parsers and a compute governor distinguish unchanged, changed, and likely-important states |
| M4: Events & Correlation | Turn streams into meaningful episodes | Correlation, expectations, evidence pinning, freeze-before-eviction, and manual “mark that” work |
| M5: Replay Workbench | Make sessions inspectable | A local timeline UI replays streams, observations, events, expectations, and provenance |
| M6: KGK Memory | Add optional durable knowledge | KGK adapter stores episodic/semantic records without becoming a core dependency |
| M7: Reasoning Layer | Let models investigate selectively | Small VLM observes selected evidence; large VLM reviews event windows with citations |
| M8: ReSpeaker Reference Build | Prove MAP on real hardware | XVF3800/XIAO workflow correlates audio, serial, USB, terminal, screen, and camera evidence |
| M9: SDK & Release | Make MAP reusable | Versioned contracts, plugin tooling, samples, docs, migration policy, and release packaging exist |

## Sequencing rules

- M0 contracts may evolve while the repository is private, but every breaking change must update tests and the schema version.
- M1 must establish lifecycle and failure boundaries before M2 adds hardware and high-rate streams.
- M2 must retain original evidence and provenance before M3 adds interpretations.
- M3's small observer never becomes the sole authority; M7 can review the original retained evidence.
- M4 provides the pin/freeze policy used by M5 replay and M6 memory.
- M8 consumes the SDK surfaces proven by M0-M7; ReSpeaker-specific code does not leak into core.
- M9 begins only after the reference build exposes real extension and compatibility needs.
