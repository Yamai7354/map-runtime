"""Synthetic components used by the M0 demo and acceptance tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic_ns

from map_runtime.contracts import (
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    EventEnvelope,
    PluginManifest,
    TimelinePoint,
)
from map_runtime.ports import PublishEvent


@dataclass(slots=True)
class SyntheticSource:
    session_id: str = "demo-session"
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.synthetic-source",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            description="Emits one deterministic-shape event for the M0 proof.",
        )
    )
    stopped: bool = False

    async def initialize(self, settings: dict[str, object]) -> None:
        del settings

    async def start(self, publish: PublishEvent) -> None:
        event = EventEnvelope.new(
            timestamp=TimelinePoint(datetime.now(UTC), monotonic_ns()),
            source=self.manifest.name,
            type="map.demo.observed",
            session_id=self.session_id,
            payload={"message": "MAP Runtime source-to-consumer path is working"},
        )
        await publish(event)

    async def stop(self) -> None:
        self.stopped = True

    async def health(self) -> ComponentHealth:
        return ComponentHealth(ComponentStatus.HEALTHY)

    async def dispose(self) -> None:
        pass


@dataclass(slots=True)
class RecordingConsumer:
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.recording-consumer",
            version="0.1.0",
            roles=frozenset({ComponentRole.CONSUMER}),
            description="Records normalized events for the M0 proof.",
        )
    )
    event_types: frozenset[str] = frozenset({"*"})
    events: list[EventEnvelope] = field(default_factory=list)

    async def handle(self, event: EventEnvelope) -> None:
        self.events.append(event)
