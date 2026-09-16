# Getting Started

MAP Runtime requires Python 3.12 and works without Docker or a network service.

## Install and verify

```powershell
uv sync
uv run pytest
uv run map-runtime demo
```

Install only the hardware capabilities you need:

```powershell
uv sync --extra camera --extra sensors
uv sync --extra voice
```

The voice extra is intentionally separate because Chatterbox Turbo brings a pinned GPU/PyTorch stack.

## Real sources

Run the Rocketfish camera checkpoint:

```powershell
uv run map-runtime camera-smoke --device-index 0
```

Run a complete local session after adjusting device indices, COM port, and the terminal-tail path in the configuration:

```powershell
uv run map-runtime run examples/respeaker-xiao.toml --seconds 30
```

Every run creates `sessions/<session-id>/session.json`, `events.sqlite3`, and local media. Build an inspectable replay with:

```powershell
uv run map-runtime replay sessions/<session-id>
```

## Storage model

- `FilesystemMediaStore` keeps raw media local, content-addressed, and checksum-verified.
- `SQLiteEventStore` keeps normalized operational events and provenance; it is not semantic memory.
- KGK receives only policy-approved meaningful interpretations.
- MAR receives a bounded context bundle and may request additional evidence through MAP's read-only expander.

## Integration guides

- [Architecture](ARCHITECTURE.md)
- [Plugin SDK](SDK.md)
- [KGK](integrations/kgk.md)
- [MAR](integrations/mar.md)
- [APE boundary](integrations/ape.md)
- [Chatterbox Turbo](integrations/chatterbox.md)
- [ReSpeaker/XIAO](reference/respeaker-xiao.md)
- [Security](SECURITY.md)
