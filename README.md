# MAP Runtime

**Modular Attention and Perception Runtime** is a local-first runtime for connecting AI agents to live sensory streams, digital environments, and physical systems.

MAP turns independently replaceable sources into a synchronized, inspectable flow:

```text
sources -> sensory buffers -> perception -> attention -> normalized events
        -> correlation -> optional memory -> reasoning -> consumers
```

The first reference implementation will support ReSpeaker XVF3800/XIAO hardware work by aligning camera, microphone, terminal, serial, USB, and screen evidence on one canonical timeline.

## Architectural commitments

- Subsystems communicate through contracts, events, and references; no provider owns another provider.
- Raw media remains in a local sensory/media store. Events and optional memory adapters retain references and provenance.
- KGK is an optional memory/provenance adapter, never a runtime dependency.
- Cheap local observation runs first; selective small-VLM and event-driven large-VLM review come later.
- Speech synthesis is an optional output-provider boundary. APE may supply expressive intent, but MAP never receives or infers character psychology.
- Permissions are declared per plugin. Terminal and device observation begin read-only.
- Docker is not required for local development.

## Current state

M0 is implemented as a deliberately small vertical slice:

- core event, evidence, time, media, ROI, and plugin contracts;
- an in-process event bus and plugin registry;
- a runtime that connects sources to consumers;
- a synthetic source and recording consumer proving end-to-end flow;
- tests and a runnable demo.

M1 and M2 are fully ticketed, but not claimed as implemented. See [M0-M2 implementation tickets](docs/tickets/M0-M2.md).

The agreed APE/MAP ownership boundary and planned Chatterbox Turbo adapter are documented in [APE integration](docs/integrations/ape.md) and [voice integration tickets](docs/tickets/VOICE.md).

## Run the M0 demo

Requires Python 3.12 and `uv`.

```powershell
uv run map-runtime demo
uv run pytest
```

The demo emits one normalized synthetic event and prints the event as JSON after a consumer receives it.
The repository-local, ignored `uv` cache keeps package extraction on the same drive as this Windows checkout.

## Repository guide

```text
src/map_runtime/       runtime contracts and M0 implementation
tests/                 acceptance-oriented tests
docs/ARCHITECTURE.md   system boundaries and invariants
docs/ROADMAP.md        M0-M9 milestone roadmap
docs/tickets/          implementation-ready work
docs/decisions/        architecture decision records
```
