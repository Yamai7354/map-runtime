# Security and Permission Review

## Defaults

- Sources observe only. Camera, microphone, screen, terminal, serial, and USB access are declared separately.
- Local media writes are scoped to the configured `FilesystemMediaStore` root; reads reject paths escaping that root.
- SQLite and session artifacts remain under the configured session directory.
- Network access and shell execution are denied by the default `PermissionPolicy` and require an explicit host-application grant.
- MAP Core contains no unrestricted shell-control interface.
- Configuration exports redact keys containing `secret`, `token`, `password`, or `key`.
- `ActionAuditLog` lets host applications record approved and denied active operations as JSONL.

## Privacy boundary

Raw camera, microphone, and screen material remains local unless a separately granted provider transmits it. KGK promotion denies raw stream exhaust and keeps evidence references rather than media bytes. Character-runtime (CRS, formerly APE) personality and private character state are not MAP data.

## Release review

Before publishing, run the release checker, inspect the built wheel, and verify that no `.env`, session database, recordings, screenshots, model files, credentials, host-specific secrets, or local caches are tracked. The `sessions/`, `media/`, `data/`, and `.env` paths are ignored by default.

Security reports should include the MAP version, provider manifest, granted capabilities, and the smallest reproducible evidence window that does not disclose unrelated private content.
