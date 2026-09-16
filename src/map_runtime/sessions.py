"""Session lifecycle and exportable manifests."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass(slots=True)
class SessionManifest:
    session_id: str
    started_at: datetime
    ended_at: datetime | None = None
    sources: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["started_at"] = self.started_at.isoformat()
        data["ended_at"] = self.ended_at.isoformat() if self.ended_at else None
        return data


class SessionManager:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.current: SessionManifest | None = None

    @property
    def session_dir(self) -> Path:
        if self.current is None:
            raise RuntimeError("no active session")
        return self.root / self.current.session_id

    def start(
        self, *, session_id: str | None = None, metadata: dict[str, Any] | None = None
    ) -> SessionManifest:
        if self.current is not None:
            raise RuntimeError("a session is already active")
        manifest = SessionManifest(
            session_id=session_id or f"session_{uuid4().hex}",
            started_at=datetime.now(UTC),
            metadata=dict(metadata or {}),
        )
        self.current = manifest
        self.session_dir.mkdir(parents=True, exist_ok=False)
        self._write()
        return manifest

    def add_source(self, source_id: str) -> None:
        if self.current is None:
            raise RuntimeError("no active session")
        if source_id not in self.current.sources:
            self.current.sources.append(source_id)
            self._write()

    def remove_source(self, source_id: str) -> None:
        if self.current is None:
            raise RuntimeError("no active session")
        if source_id in self.current.sources:
            self.current.sources.remove(source_id)
            self._write()

    def end(self) -> SessionManifest:
        if self.current is None:
            raise RuntimeError("no active session")
        self.current.ended_at = datetime.now(UTC)
        self._write()
        manifest = self.current
        self.current = None
        return manifest

    def _write(self) -> None:
        assert self.current is not None
        target = self.session_dir / "session.json"
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(self.current.to_dict(), indent=2), encoding="utf-8")
        temporary.replace(target)
