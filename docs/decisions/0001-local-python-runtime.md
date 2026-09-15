# ADR 0001: Local Python runtime without mandatory containers

- Status: accepted
- Date: 2026-09-15

## Decision

Build MAP Runtime as a Python 3.12 package with standard-library-only runtime dependencies during M0. Use protocol-based provider boundaries, immutable dataclass contracts, an in-process event bus for the first proof, and `uv` for reproducible local development. Do not require Docker.

## Why

Python has direct access to the camera, audio, serial, USB, model, and Windows tooling needed by the ReSpeaker reference implementation. A dependency-light core keeps contracts portable and startup understandable. Containers would add device-passthrough and Windows integration friction before MAP has a deployment problem that warrants them.

## Consequences

- M1 may add small, justified libraries for schema validation, configuration, and observability.
- M2 can use SQLite plus local files for metadata and media without adding a server.
- Providers that need heavier dependencies remain optional extras or separately packaged plugins.
- Deployment choices can be revisited in an ADR after the local reference build is measured.
