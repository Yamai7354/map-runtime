"""Capability review and audit primitives for host applications."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from map_runtime.contracts import Capability, PluginManifest


class PermissionDeniedError(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class PermissionDecision:
    provider: str
    allowed: bool
    granted: tuple[Capability, ...]
    denied: tuple[Capability, ...]
    reason: str


class PermissionPolicy:
    """Read-only/local-write defaults; network and shell need an explicit grant."""

    DEFAULT_GRANTS = frozenset(
        {
            Capability.OBSERVE_CAMERA,
            Capability.OBSERVE_MICROPHONE,
            Capability.OBSERVE_SCREEN,
            Capability.OBSERVE_TERMINAL,
            Capability.OBSERVE_SERIAL,
            Capability.OBSERVE_USB,
            Capability.WRITE_LOCAL_MEDIA,
        }
    )

    def __init__(self, grants: frozenset[Capability] = DEFAULT_GRANTS) -> None:
        self.grants = grants

    def review(self, manifest: PluginManifest) -> PermissionDecision:
        denied = tuple(sorted(manifest.capabilities - self.grants, key=str))
        granted = tuple(sorted(manifest.capabilities & self.grants, key=str))
        return PermissionDecision(
            manifest.name,
            not denied,
            granted,
            denied,
            "all requested capabilities are granted" if not denied else "explicit grant required",
        )

    def require(self, manifest: PluginManifest) -> None:
        decision = self.review(manifest)
        if decision.denied:
            names = ", ".join(item.value for item in decision.denied)
            raise PermissionDeniedError(
                f"provider {manifest.name!r} requires explicit capability grant(s): {names}"
            )


class ActionAuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, *, provider: str, action: str, approved: bool, details: dict[str, object]) -> None:
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "provider": provider,
            "action": action,
            "approved": approved,
            "details": details,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")
