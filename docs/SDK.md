# Plugin SDK v1

MAP plugin API v1 is frozen after validation by both reference implementations: ReSpeaker/XIAO perception and Chatterbox Turbo synthesis.

## Provider contract

Every provider publishes a `PluginManifest` with a unique name, provider version, roles, required capabilities, and `api_version=1`. `PluginRegistry` rejects incompatible API versions, duplicate names, or capabilities not granted by its `PermissionPolicy`.

The stable public protocols are:

- `SourceProvider`
- `PerceptionProvider`
- `AttentionProvider`
- `MediaStore`
- `EventStore`
- `KnowledgeProvider`
- `Consumer`
- `OutputProvider`
- `SpeechSynthesisProvider`
- `ReasoningProvider`

Copyable scaffolds for each role live in `map_runtime.sdk`. Subclass the narrowest template, declare only necessary capabilities, and override its role-specific operation. Providers with lifecycle behavior implement `initialize`, `start`, `health`, `stop`, and `dispose`; cleanup must remain idempotent.

```python
from map_runtime.contracts import ComponentRole, PluginManifest
from map_runtime.sdk import ConsumerProviderTemplate


class MyConsumer(ConsumerProviderTemplate):
    manifest = PluginManifest(
        name="example.consumer",
        version="1.0.0",
        roles=frozenset({ComponentRole.CONSUMER}),
        api_version=1,
    )
    event_types = frozenset({"example.observed"})

    async def handle(self, event):
        print(event.event_id)
```

## Compatibility policy

- API v1 additions may introduce optional fields with defaults.
- Removing or renaming fields, changing semantics, or adding required methods needs a new API major version.
- Provider package versions are independent from the plugin API version.
- Capability mismatches fail during registration with a human-readable error.
- Raw media stays behind `MediaReference`; event payloads never embed it.

Contract fixtures intended for character runtimes (CRS, formerly APE) and MAR live under `fixtures/`. The speech v1 fixture is `fixtures/speech/request-v1.json`.
