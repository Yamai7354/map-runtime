"""Replaceable provider interfaces for MAP Runtime."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Protocol

from map_runtime.contracts import (
    ComponentHealth,
    Episode,
    EventEnvelope,
    KnowledgePromotion,
    KnowledgeRecord,
    MediaReference,
    Observation,
    PluginManifest,
    SpeechCapabilitySchema,
    SpeechSynthesisRequest,
    SynthesisResult,
    TimeRange,
)

EventHandler = Callable[[EventEnvelope], Awaitable[None]]
PublishEvent = Callable[[EventEnvelope], Awaitable[None]]


class Subscription(Protocol):
    def close(self) -> None: ...


class EventBus(Protocol):
    def subscribe(
        self,
        event_type: str,
        handler: EventHandler,
        *,
        source_id: str | None = None,
    ) -> Subscription: ...

    async def publish(self, event: EventEnvelope) -> None: ...


class PluginProvider(Protocol):
    manifest: PluginManifest

    async def initialize(self, settings: dict[str, Any]) -> None: ...

    async def start(self, publish: PublishEvent) -> None: ...

    async def health(self) -> ComponentHealth: ...

    async def stop(self) -> None: ...

    async def dispose(self) -> None: ...


class SourceProvider(PluginProvider, Protocol):
    pass


# Original name retained for downstream callers created against M0.
Source = SourceProvider


class PerceptionProvider(Protocol):
    manifest: PluginManifest

    async def perceive(self, evidence: Sequence[MediaReference]) -> Sequence[Observation]: ...


class AttentionProvider(Protocol):
    manifest: PluginManifest

    async def select(self, observations: Sequence[Observation]) -> Sequence[Observation]: ...


class MediaStore(Protocol):
    manifest: PluginManifest

    async def put(
        self, content: bytes, *, media_type: str, time_range: TimeRange
    ) -> MediaReference: ...

    async def read(self, reference: MediaReference) -> bytes: ...


class KnowledgeProvider(Protocol):
    manifest: PluginManifest

    async def promote(self, promotion: KnowledgePromotion) -> str: ...

    async def search(self, query: str, *, limit: int = 10) -> Sequence[KnowledgeRecord]: ...


class ReasoningProvider(Protocol):
    manifest: PluginManifest

    async def review(self, episode: Episode) -> EventEnvelope: ...


class ReasoningConsumer(Protocol):
    manifest: PluginManifest

    async def reason(self, context: Any) -> Any: ...


class Consumer(Protocol):
    manifest: PluginManifest
    event_types: frozenset[str]

    async def handle(self, event: EventEnvelope) -> None: ...


class EventStore(Protocol):
    manifest: PluginManifest

    async def append(self, event: EventEnvelope) -> None: ...

    async def query(self, **filters: Any) -> Sequence[EventEnvelope]: ...


class OutputProvider(Protocol):
    manifest: PluginManifest

    async def emit(self, payload: bytes, *, media_type: str) -> None: ...


class SpeechSynthesisProvider(Protocol):
    manifest: PluginManifest

    def capabilities(self) -> SpeechCapabilitySchema: ...

    async def synthesize(self, request: SpeechSynthesisRequest) -> SynthesisResult: ...

    async def health(self) -> ComponentHealth: ...


class SmallVlmProvider(Protocol):
    manifest: PluginManifest

    async def observe(
        self, evidence: Sequence[MediaReference], *, question: str
    ) -> Sequence[Observation]: ...


class SpeechTranscriptionProvider(Protocol):
    manifest: PluginManifest

    async def transcribe(self, audio: MediaReference) -> Sequence[Observation]: ...

    async def health(self) -> ComponentHealth: ...
