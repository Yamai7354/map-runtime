"""Validated, versioned TOML configuration for local MAP sessions."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast


class ConfigurationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    version: int
    session_root: Path
    config_dir: Path
    sources: tuple[dict[str, Any], ...] = ()
    plugins: dict[str, dict[str, Any]] = field(default_factory=dict)
    buffers: dict[str, Any] = field(default_factory=dict)
    storage: dict[str, Any] = field(default_factory=dict)
    knowledge: dict[str, Any] = field(default_factory=dict)
    compute: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> RuntimeConfig:
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigurationError(f"config: {exc}") from exc
        version = data.get("version")
        if version != 1:
            raise ConfigurationError("version: expected 1")
        raw_root = data.get("session_root")
        if not isinstance(raw_root, str) or not raw_root.strip():
            raise ConfigurationError("session_root: expected a non-empty path")
        raw_sources = data.get("sources", [])
        if not isinstance(raw_sources, list):
            raise ConfigurationError("sources: expected an array of tables")
        for index, source in enumerate(raw_sources):
            if not isinstance(source, dict) or not source.get("type"):
                raise ConfigurationError(f"sources[{index}].type: required")
        return cls(
            version=version,
            session_root=(path.parent / raw_root).resolve(),
            config_dir=path.parent.resolve(),
            sources=tuple(dict(item) for item in raw_sources),
            plugins=dict(data.get("plugins", {})),
            buffers=dict(data.get("buffers", {})),
            storage=dict(data.get("storage", {})),
            knowledge=dict(data.get("knowledge", {})),
            compute=dict(data.get("compute", {})),
        )

    def redacted(self) -> dict[str, Any]:
        def clean(value: Any) -> Any:
            if isinstance(value, dict):
                return {
                    key: "***"
                    if any(term in key.lower() for term in ("secret", "token", "password", "key"))
                    else clean(item)
                    for key, item in value.items()
                }
            if isinstance(value, list):
                return [clean(item) for item in value]
            return value

        return cast(
            dict[str, Any],
            clean(
                {
                    "version": self.version,
                    "session_root": str(self.session_root),
                    "sources": list(self.sources),
                    "plugins": self.plugins,
                    "buffers": self.buffers,
                    "storage": self.storage,
                    "knowledge": self.knowledge,
                    "compute": self.compute,
                }
            ),
        )
