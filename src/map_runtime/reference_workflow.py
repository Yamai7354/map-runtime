"""End-to-end processor for retained ReSpeaker/XIAO sessions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from map_runtime.contracts import ComponentHealth, EventEnvelope
from map_runtime.event_store import SQLiteEventStore
from map_runtime.knowledge import PromotionPolicy
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.ports import KnowledgeProvider, ReasoningConsumer
from map_runtime.reasoning import EvidenceExpander, MultimodalContextAssembler
from map_runtime.reference import XiaoResetStateMachine


@dataclass(frozen=True, slots=True)
class ReferenceRunReport:
    session_id: str
    source_event_count: int
    derived_event_ids: tuple[str, ...]
    reset_event_id: str
    promoted_record_id: str | None
    reasoning_result: Any
    expansion_event_counts: tuple[int, ...]
    expansion_media_counts: tuple[int, ...]


class ReferenceSessionProcessor:
    """Runs correlation -> preservation -> KGK -> MAR -> expansion over one session."""

    def __init__(
        self,
        event_store: SQLiteEventStore,
        media_store: FilesystemMediaStore,
        *,
        knowledge: KnowledgeProvider | None = None,
        reasoner: ReasoningConsumer | None = None,
    ) -> None:
        self.event_store = event_store
        self.media_store = media_store
        self.knowledge = knowledge
        self.reasoner = reasoner

    async def process_reset(
        self,
        session_id: str,
        *,
        health: dict[str, ComponentHealth] | None = None,
    ) -> ReferenceRunReport:
        source_events = tuple(
            event
            for event in await self.event_store.query(session_id=session_id)
            if event.source_id != "map.reference.xiao-reset"
        )
        machine = XiaoResetStateMachine()
        derived: list[EventEnvelope] = []
        for event in source_events:
            for interpretation in machine.process(event):
                await self.event_store.append(interpretation)
                derived.append(interpretation)
        reset = next(
            (event for event in reversed(derived) if event.event_type == "map.device.reset"),
            None,
        )
        if reset is None:
            raise ValueError("session does not contain a complete XIAO reset sequence")
        for reference in reset.evidence_refs:
            if reference.kind == "event":
                self.event_store.preserve(reference.reference)
        self.event_store.preserve(reset.event_id, pinned=True)

        promoted: str | None = None
        if self.knowledge is not None:
            promotion = PromotionPolicy().build_promotion(reset)
            promoted = await self.knowledge.promote(promotion)

        all_events = await self.event_store.query(session_id=session_id)
        context = await MultimodalContextAssembler(self.knowledge).assemble(
            reset,
            all_events,
            health=health,
            expected_streams=frozenset(
                {
                    "map.camera.opencv",
                    "map.serial",
                    "map.usb.serial-devices",
                }
            ),
            window_seconds=15.0,
        )
        reasoning_result: Any = None
        expansion_event_counts: list[int] = []
        expansion_media_counts: list[int] = []
        if self.reasoner is not None:
            reasoning_result = await self.reasoner.reason(context)
            expander = EvidenceExpander(self.event_store, self.media_store)
            for request in getattr(reasoning_result, "evidence_requests", ()):
                expansion = await expander.expand(request, anchor=reset)
                expansion_event_counts.append(len(expansion.events))
                expansion_media_counts.append(len(expansion.media))
        return ReferenceRunReport(
            session_id,
            len(source_events),
            tuple(event.event_id for event in derived),
            reset.event_id,
            promoted,
            reasoning_result,
            tuple(expansion_event_counts),
            tuple(expansion_media_counts),
        )
