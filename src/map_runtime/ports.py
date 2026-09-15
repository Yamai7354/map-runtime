"""Replaceable provider interfaces for MAP Runtime."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol

from map_runtime.contracts import (
    Episode,
    EventEnvelope,
    MediaReference,
    Observation,
    PluginManifest,
    TimeRange,
)


EventHandler = Callable[[EventEnvelope], Awaitable[None]]
PublishEvent = Callable[[EventEnvelope], Awaitable[None]]


class Subscription(Protocol):
    def close(self) -> None: ...


class EventBus(Protocol):
    def subscribe(self, event_type: str, handler: EventHandler) -> Subscription: ...

    async def publish(self, event: EventEnvelope) -> None: ...


class Source(Protocol):
    manifest: PluginManifest

    async def start(self, publish: PublishEvent) -> None: ...

    async def stop(self) -> None: ...


class PerceptionProvider(Protocol):
    manifest: PluginManifest

    async def perceive(self, evidence: Sequence[MediaReference]) -> Sequence[Observation]: ...


class AttentionProvider(Protocol):
    manifest: PluginManifest

    async def select(self, observations: Sequence[Observation]) -> Sequence[Observation]: ...


class MediaStore(Protocol):
    manifest: PluginManifest

    async def put(self, content: bytes, *, media_type: str, time_range: TimeRange) -> MediaReference: ...

    async def read(self, reference: MediaReference) -> bytes: ...


class MemoryProvider(Protocol):
    manifest: PluginManifest

    async def remember(self, episode: Episode) -> str: ...

    async def search(self, query: str, *, limit: int = 10) -> Sequence[Episode]: ...


class ReasoningProvider(Protocol):
    manifest: PluginManifest

    async def review(self, episode: Episode) -> EventEnvelope: ...


class Consumer(Protocol):
    manifest: PluginManifest
    event_types: frozenset[str]

    async def handle(self, event: EventEnvelope) -> None: ...
