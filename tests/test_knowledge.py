import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from map_runtime.contracts import EventEnvelope, TimelinePoint
from map_runtime.knowledge import KGKKnowledgeProvider, PromotionPolicy


def event(event_type: str, *, confidence: float = 1.0, metadata=None, payload=None):
    return EventEnvelope.new(
        timestamp=TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), 1, "clock"),
        source="map.camera.opencv",
        type=event_type,
        session_id="session",
        confidence=confidence,
        metadata=metadata or {},
        payload=payload or {},
    )


@pytest.mark.parametrize(
    "event_type",
    [
        "map.camera.frame",
        "map.microphone.chunk",
        "map.screen.frame",
        "map.health.status",
        "map.serial.message",
    ],
)
def test_promotion_policy_rejects_raw_exhaust_and_heartbeats(event_type: str) -> None:
    assert not PromotionPolicy().decide(event(event_type)).promote


def test_promotion_policy_accepts_meaningful_interpretation_with_provenance() -> None:
    observed = event("map.usb.disconnected")
    interpreted = event(
        "map.device.reset",
        confidence=0.8,
        metadata={"record_kind": "interpretation", "model": "rules", "model_version": "1"},
        payload={
            "subject": "XIAO",
            "summary": "device reset and recovered",
            "observation_event_ids": [observed.event_id],
        },
    )
    promotion = PromotionPolicy().build_promotion(interpreted)
    assert promotion.source_event_ids == (interpreted.event_id, observed.event_id)
    assert promotion.subject_label == "XIAO"
    assert promotion.model == "rules"


def test_custom_knowledge_provider_contract_is_not_kgk_specific() -> None:
    class CustomProvider:
        async def promote(self, promotion):
            return f"custom:{promotion.source_event_ids[0]}"

        async def search(self, query, *, limit=10):
            return ()

    promotion = PromotionPolicy().build_promotion(event("map.device.reset"))
    assert asyncio.run(CustomProvider().promote(promotion)).startswith("custom:")


def test_kgk_provider_delegates_search_results_without_core_dependency() -> None:
    statement = SimpleNamespace(
        id="statement-1",
        provenance=SimpleNamespace(confidence=0.9, source="map-runtime", source_id="event-1"),
    )
    hydrated = SimpleNamespace(
        statement=statement,
        subject=SimpleNamespace(label="XIAO"),
        relation=SimpleNamespace(label="device_reset"),
        object=SimpleNamespace(label="recovered"),
    )
    result = SimpleNamespace(entity=SimpleNamespace(id="entity-1"))

    class Kernel:
        def search_hybrid(self, query, *, top_k):
            assert query == "reset" and top_k == 2
            return [result]

        def query_scoped(self, *, subject_id):
            assert subject_id == "entity-1"
            return [hydrated]

    records = asyncio.run(KGKKnowledgeProvider(Kernel()).search("reset", limit=2))
    assert records[0].record_id == "statement-1"
    assert records[0].provenance["source_id"] == "event-1"
