"""Knowledge promotion policy and the reference KGK adapter."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from map_runtime.contracts import (
    ComponentRole,
    Confidence,
    EventEnvelope,
    KnowledgePromotion,
    KnowledgeRecord,
    PluginManifest,
)


@dataclass(frozen=True, slots=True)
class PromotionDecision:
    promote: bool
    reason: str


class PromotionPolicy:
    _RAW_PREFIXES = ("map.camera.", "map.microphone.", "map.screen.")
    _TRIVIAL_TYPES = frozenset({"map.health.status", "map.serial.message"})
    _MEANINGFUL_TYPES = frozenset(
        {
            "map.device.reset",
            "map.firmware.flash.completed",
            "map.environment.relationship",
            "map.manual.mark",
        }
    )

    def decide(self, event: EventEnvelope) -> PromotionDecision:
        if event.event_type.startswith(self._RAW_PREFIXES):
            return PromotionDecision(False, "raw sensory media is evidence, not knowledge")
        if event.event_type in self._TRIVIAL_TYPES:
            return PromotionDecision(False, "operational heartbeat is not durable knowledge")
        if event.confidence.value < 0.5:
            return PromotionDecision(False, "confidence below promotion floor")
        if event.metadata.get("promote") is True or event.metadata.get("retention") == "explicit":
            return PromotionDecision(True, "explicit promotion request")
        if event.event_type in self._MEANINGFUL_TYPES:
            return PromotionDecision(True, "meaningful event type")
        if event.metadata.get("record_kind") == "interpretation":
            return PromotionDecision(True, "derived interpretation with provenance")
        return PromotionDecision(False, "event is operational or redundant")

    def build_promotion(self, event: EventEnvelope) -> KnowledgePromotion:
        decision = self.decide(event)
        if not decision.promote:
            raise ValueError(f"event is not promotable: {decision.reason}")
        subject = str(event.payload.get("subject", event.source_id))
        object_label = str(
            event.payload.get("summary", event.payload.get("state", event.event_type))
        )
        source_ids = [event.event_id]
        contributing = event.payload.get("observation_event_ids")
        if isinstance(contributing, list):
            source_ids.extend(str(item) for item in contributing)
        raw_model = event.metadata.get("model")
        raw_model_version = event.metadata.get("model_version")
        return KnowledgePromotion(
            subject_label=subject,
            subject_type=str(event.payload.get("subject_type", "MAPSource")),
            relation=event.event_type.removeprefix("map.").replace(".", "_"),
            object_label=object_label,
            object_type=str(event.payload.get("object_type", "Episode")),
            namespace=f"map.{event.session_id}",
            confidence=event.confidence,
            source_event_ids=tuple(dict.fromkeys(source_ids)),
            evidence_refs=event.evidence_refs,
            observed_at=event.timestamp.wall_time,
            model=raw_model if isinstance(raw_model, str) else None,
            model_version=raw_model_version if isinstance(raw_model_version, str) else None,
            properties={
                "event_type": event.event_type,
                "correlation_id": event.correlation_id,
                "clock_id": event.timestamp.clock_id,
            },
        )


class KGKKnowledgeProvider:
    manifest = PluginManifest(
        name="map.knowledge.kgk",
        version="0.1.0",
        roles=frozenset({ComponentRole.KNOWLEDGE}),
    )

    def __init__(self, kernel: Any) -> None:
        self.kernel = kernel

    async def promote(self, promotion: KnowledgePromotion) -> str:
        return await asyncio.to_thread(self._promote_sync, promotion)

    def _promote_sync(self, promotion: KnowledgePromotion) -> str:
        try:
            from kgk import (  # type: ignore[import-not-found]
                EntityCreate,
                EpistemicStatus,
                ProvenanceRecord,
                RelationCreate,
                StatementCreate,
            )
        except ImportError as exc:
            raise RuntimeError("KGK adapter requires an installed Knowledge Graph Kernel") from exc
        evidence = [item.reference for item in promotion.evidence_refs]
        provenance = ProvenanceRecord(
            source="map-runtime",
            source_id=promotion.source_event_ids[0],
            confidence=promotion.confidence.value,
            observed_at=promotion.observed_at,
            metadata={
                "source_event_ids": list(promotion.source_event_ids),
                "evidence_refs": evidence,
                "model": promotion.model,
                "model_version": promotion.model_version,
            },
        )
        payload = StatementCreate(
            subject=EntityCreate(
                label=promotion.subject_label,
                type=promotion.subject_type,
                namespace=promotion.namespace,
            ),
            relation=RelationCreate(
                label=promotion.relation,
                namespace=promotion.namespace,
            ),
            object=EntityCreate(
                label=promotion.object_label,
                type=promotion.object_type,
                namespace=promotion.namespace,
            ),
            provenance=provenance,
            namespace=promotion.namespace,
            properties={
                **promotion.properties,
                "source_event_ids": list(promotion.source_event_ids),
                "evidence_refs": evidence,
                "model": promotion.model,
                "model_version": promotion.model_version,
            },
            valid_from=promotion.observed_at,
            epistemic_status=EpistemicStatus.HYPOTHESIS,
        )
        result = self.kernel.ingest(payload)
        return str(result.statement.id)

    async def search(self, query: str, *, limit: int = 10) -> tuple[KnowledgeRecord, ...]:
        results = await asyncio.to_thread(self.kernel.search_hybrid, query, top_k=limit)
        records = []
        for result in results:
            statements = await asyncio.to_thread(
                self.kernel.query_scoped, subject_id=result.entity.id
            )
            for hydrated in statements:
                if not (hydrated.subject and hydrated.relation and hydrated.object):
                    continue
                statement = hydrated.statement
                records.append(
                    KnowledgeRecord(
                        str(statement.id),
                        str(hydrated.subject.label),
                        str(hydrated.relation.label),
                        str(hydrated.object.label),
                        Confidence(float(statement.provenance.confidence)),
                        {
                            "source": statement.provenance.source,
                            "source_id": statement.provenance.source_id,
                        },
                    )
                )
                if len(records) >= limit:
                    return tuple(records)
        return tuple(records)
