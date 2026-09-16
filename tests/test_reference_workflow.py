import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from map_runtime.contracts import (
    Confidence,
    EventEnvelope,
    EvidenceReference,
    KnowledgeRecord,
    TimelinePoint,
    TimeRange,
)
from map_runtime.event_store import SQLiteEventStore
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.reasoning import EvidenceExpansionRequest
from map_runtime.reference_workflow import ReferenceSessionProcessor


class KnowledgeFake:
    def __init__(self):
        self.promotion = None

    async def promote(self, promotion):
        self.promotion = promotion
        return "knowledge-1"

    async def search(self, query, *, limit=10):
        return (KnowledgeRecord("knowledge-1", "XIAO", "reset", "ready", Confidence(1.0)),)


class ReasonerFake:
    async def reason(self, context):
        return SimpleNamespace(
            output={"observed": context.trigger_event.event_type},
            evidence_requests=(
                EvidenceExpansionRequest("nearby_streams", before_seconds=20, after_seconds=5),
            ),
        )


def event(index, event_type, payload=None, *, source="map.serial"):
    return EventEnvelope.new(
        timestamp=TimelinePoint(
            datetime(2026, 9, 16, tzinfo=UTC) + timedelta(seconds=index), index * 1_000_000_000, "clock"
        ),
        source=source,
        type=event_type,
        session_id="session",
        payload=payload or {},
    )


def test_reference_session_runs_entire_evidence_loop(tmp_path: Path) -> None:
    async def run():
        store = SQLiteEventStore(tmp_path / "events.sqlite3")
        media = FilesystemMediaStore(tmp_path / "media")
        frame = event(1, "map.camera.frame", source="map.camera.opencv")
        point = frame.timestamp
        reference = await media.put(
            b"jpeg", media_type="image/jpeg", time_range=TimeRange(point, point)
        )
        frame = EventEnvelope.new(
            timestamp=point,
            source="map.camera.opencv",
            type="map.camera.frame",
            session_id="session",
            evidence=(EvidenceReference("media", reference.uri, media=reference),),
        )
        sequence = (
            frame,
            event(2, "map.serial.disconnected"),
            event(3, "map.usb.disconnected", source="map.usb.serial-devices"),
            event(4, "map.serial.reconnected"),
            event(5, "map.usb.connected", source="map.usb.serial-devices"),
            event(6, "map.serial.message", {"text": "Wi-Fi connected. XIAO IP: 1.2.3.4"}),
        )
        for item in sequence:
            await store.append(item)
        knowledge = KnowledgeFake()
        report = await ReferenceSessionProcessor(
            store, media, knowledge=knowledge, reasoner=ReasonerFake()
        ).process_reset("session")
        assert report.promoted_record_id == "knowledge-1"
        assert report.expansion_event_counts[0] >= len(sequence)
        assert report.expansion_media_counts == (1,)
        assert knowledge.promotion.source_event_ids[0] == report.reset_event_id
        store.close()

    asyncio.run(run())
