"""Multimodal context assembly and the reference MAR reasoning adapter."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from map_runtime.contracts import (
    ComponentHealth,
    ComponentRole,
    EventEnvelope,
    KnowledgeRecord,
    MediaReference,
    PluginManifest,
    RegionOfInterest,
)
from map_runtime.event_store import SQLiteEventStore
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.ports import KnowledgeProvider


@dataclass(frozen=True, slots=True)
class MultimodalContext:
    trigger_event: EventEnvelope
    nearby_events: tuple[EventEnvelope, ...]
    evidence_refs: tuple[str, ...]
    source_health: dict[str, dict[str, Any]]
    relevant_knowledge: tuple[KnowledgeRecord, ...]
    uncertainty: tuple[str, ...]
    missing_streams: tuple[str, ...]
    attention_state: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "trigger_event": self.trigger_event.to_dict(),
            "nearby_events": [event.to_dict() for event in self.nearby_events],
            "evidence_refs": list(self.evidence_refs),
            "source_health": self.source_health,
            "relevant_knowledge": [asdict(item) for item in self.relevant_knowledge],
            "uncertainty": list(self.uncertainty),
            "missing_streams": list(self.missing_streams),
            "attention_state": self.attention_state,
        }


class MultimodalContextAssembler:
    def __init__(self, knowledge: KnowledgeProvider | None = None) -> None:
        self.knowledge = knowledge

    async def assemble(
        self,
        trigger: EventEnvelope,
        events: tuple[EventEnvelope, ...],
        *,
        health: dict[str, ComponentHealth] | None = None,
        attention_state: dict[str, Any] | None = None,
        expected_streams: frozenset[str] = frozenset(),
        window_seconds: float = 5.0,
    ) -> MultimodalContext:
        delta = int(window_seconds * 1_000_000_000)
        nearby = tuple(
            event
            for event in events
            if abs(event.timestamp.monotonic_ns - trigger.timestamp.monotonic_ns) <= delta
        )
        refs = tuple(
            dict.fromkeys(
                reference.reference for event in nearby for reference in event.evidence_refs
            )
        )
        present = frozenset(event.source_id for event in nearby)
        missing = tuple(sorted(expected_streams - present))
        uncertainty = []
        if trigger.confidence.value < 1.0:
            uncertainty.append(f"trigger confidence is {trigger.confidence.value:.3f}")
        if missing:
            uncertainty.append("expected streams are missing")
        knowledge: tuple[KnowledgeRecord, ...] = ()
        if self.knowledge is not None:
            try:
                knowledge = tuple(await self.knowledge.search(trigger.event_type, limit=5))
            except Exception as exc:  # noqa: BLE001 - optional provider failure isolation
                uncertainty.append(
                    f"knowledge provider unavailable: {type(exc).__name__}: {exc}"
                )
        return MultimodalContext(
            trigger,
            nearby,
            refs,
            {
                name: {
                    "status": item.status.value,
                    "message": item.message,
                    "details": dict(item.details),
                }
                for name, item in (health or {}).items()
            },
            knowledge,
            tuple(uncertainty),
            missing,
            dict(attention_state or {}),
        )


@dataclass(frozen=True, slots=True)
class EvidenceExpansionRequest:
    kind: Literal["time_window", "roi", "nearby_streams"]
    before_seconds: float = 5.0
    after_seconds: float = 5.0
    roi: RegionOfInterest | None = None
    source_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.before_seconds < 0 or self.after_seconds < 0:
            raise ValueError("evidence expansion windows cannot be negative")
        if self.kind == "roi" and self.roi is None:
            raise ValueError("ROI expansion requires an ROI")


@dataclass(frozen=True, slots=True)
class EvidenceExpansion:
    request: EvidenceExpansionRequest
    events: tuple[EventEnvelope, ...]
    media: tuple[MediaReference, ...]


class EvidenceExpander:
    def __init__(self, event_store: SQLiteEventStore, media_store: FilesystemMediaStore) -> None:
        self.event_store = event_store
        self.media_store = media_store

    async def expand(
        self, request: EvidenceExpansionRequest, *, anchor: EventEnvelope
    ) -> EvidenceExpansion:
        start_ns = anchor.timestamp.monotonic_ns - int(request.before_seconds * 1_000_000_000)
        end_ns = anchor.timestamp.monotonic_ns + int(request.after_seconds * 1_000_000_000)
        events = await self.event_store.query(
            session_id=anchor.session_id, start_ns=start_ns, end_ns=end_ns
        )
        if request.source_ids:
            events = tuple(event for event in events if event.source_id in request.source_ids)
        if request.kind == "roi" and request.roi is not None:
            events = tuple(
                event
                for event in events
                if event.event_type.startswith(("map.camera.", "map.screen."))
            )
        return EvidenceExpansion(request, events, self.media_store.query(start_ns, end_ns))


@dataclass(frozen=True, slots=True)
class ReasoningResult:
    run_id: str
    status: str
    output: Any
    evidence_requests: tuple[EvidenceExpansionRequest, ...] = ()
    diagnostics: dict[str, Any] = field(default_factory=dict)


class MARReasoningConsumer:
    manifest = PluginManifest(
        name="map.reasoning.mar",
        version="0.1.0",
        roles=frozenset({ComponentRole.REASONING, ComponentRole.CONSUMER}),
    )

    def __init__(self, runtime: Any, *, agent_id: str) -> None:
        self.runtime = runtime
        self.agent_id = agent_id

    async def reason(self, context: MultimodalContext) -> ReasoningResult:
        try:
            from agent_runtime import RunRequest  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("MAR adapter requires an installed Agent Runtime") from exc
        request = RunRequest(
            agent_id=self.agent_id,
            session_id=context.trigger_event.session_id,
            input=context.to_dict(),
            metadata={
                "source": "map-runtime",
                "context_schema": 1,
                "trigger_event_id": context.trigger_event.event_id,
            },
        )
        result = await self.runtime.run(request)
        requests = self._parse_requests(result.output)
        return ReasoningResult(
            str(result.run_id),
            str(result.status.value),
            result.output,
            requests,
            dict(result.diagnostics),
        )

    @staticmethod
    def _parse_requests(output: Any) -> tuple[EvidenceExpansionRequest, ...]:
        if not isinstance(output, dict):
            return ()
        raw_requests = output.get("evidence_requests")
        if not isinstance(raw_requests, list):
            return ()
        requests = []
        for raw in raw_requests:
            if not isinstance(raw, dict):
                continue
            requests.append(
                EvidenceExpansionRequest(
                    kind=raw.get("kind", "nearby_streams"),
                    before_seconds=float(raw.get("before_seconds", 5)),
                    after_seconds=float(raw.get("after_seconds", 5)),
                    source_ids=tuple(raw.get("source_ids", ())),
                )
            )
        return tuple(requests)
