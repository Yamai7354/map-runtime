"""Small copyable scaffolds for MAP plugin API v1 providers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from map_runtime.contracts import (
    ComponentHealth,
    ComponentStatus,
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
from map_runtime.ports import PublishEvent


class ProviderTemplate:
    """Lifecycle scaffold. Override only the methods your provider needs."""

    manifest: PluginManifest

    def __init__(self) -> None:
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "not initialized")

    async def initialize(self, settings: dict[str, Any]) -> None:
        del settings
        self._health = ComponentHealth(ComponentStatus.HEALTHY, "ready")

    async def start(self, publish: PublishEvent) -> None:
        del publish

    async def health(self) -> ComponentHealth:
        return self._health

    async def stop(self) -> None:
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "stopped")

    async def dispose(self) -> None:
        await self.stop()


class SourceProviderTemplate(ProviderTemplate):
    async def start(self, publish: PublishEvent) -> None:
        raise NotImplementedError


class PerceptionProviderTemplate(ProviderTemplate):
    async def perceive(self, evidence: Sequence[MediaReference]) -> Sequence[Observation]:
        raise NotImplementedError


class AttentionProviderTemplate(ProviderTemplate):
    async def select(self, observations: Sequence[Observation]) -> Sequence[Observation]:
        raise NotImplementedError


class MediaStoreTemplate(ProviderTemplate):
    async def put(
        self, content: bytes, *, media_type: str, time_range: TimeRange
    ) -> MediaReference:
        raise NotImplementedError

    async def read(self, reference: MediaReference) -> bytes:
        raise NotImplementedError


class EventStoreTemplate(ProviderTemplate):
    async def append(self, event: EventEnvelope) -> None:
        raise NotImplementedError

    async def query(self, **filters: Any) -> Sequence[EventEnvelope]:
        raise NotImplementedError


class KnowledgeProviderTemplate(ProviderTemplate):
    async def promote(self, promotion: KnowledgePromotion) -> str:
        raise NotImplementedError

    async def search(self, query: str, *, limit: int = 10) -> Sequence[KnowledgeRecord]:
        raise NotImplementedError


class ConsumerProviderTemplate(ProviderTemplate):
    event_types: frozenset[str] = frozenset()

    async def handle(self, event: EventEnvelope) -> None:
        raise NotImplementedError


class OutputProviderTemplate(ProviderTemplate):
    async def emit(self, payload: bytes, *, media_type: str) -> None:
        raise NotImplementedError


class SpeechSynthesisProviderTemplate(ProviderTemplate):
    def capabilities(self) -> SpeechCapabilitySchema:
        raise NotImplementedError

    async def synthesize(self, request: SpeechSynthesisRequest) -> SynthesisResult:
        raise NotImplementedError


class ReasoningProviderTemplate(ProviderTemplate):
    async def review(self, episode: Episode) -> EventEnvelope:
        raise NotImplementedError
