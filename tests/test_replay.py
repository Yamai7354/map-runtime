from datetime import UTC, datetime

from map_runtime.contracts import (
    ComponentHealth,
    ComponentStatus,
    Confidence,
    EventEnvelope,
    EvidenceReference,
    TimelinePoint,
    TimeRange,
)
from map_runtime.replay import EvidenceInspector, ReplayWorkbench, UnifiedTimeline, latest_health


def event(event_type: str, ns: int, *, evidence: bool = False) -> EventEnvelope:
    point = TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), ns, "clock")
    refs = (
        (EvidenceReference("media", "file:///frame.jpg", TimeRange(point, point)),)
        if evidence
        else ()
    )
    return EventEnvelope.new(
        timestamp=point,
        source="source",
        type=event_type,
        session_id="session",
        evidence=refs,
    )


def test_unified_timeline_tracks_and_synchronizes_stream_lanes() -> None:
    camera = event("map.camera.frame", 10, evidence=True)
    serial = event("map.serial.message", 10)
    correlated = event("map.device.reset", 12)
    timeline = UnifiedTimeline((correlated, serial, camera))
    assert timeline.lanes() == ("video", "serial", "events")
    assert {item.event.event_id for item in timeline.at(10)} == {
        camera.event_id,
        serial.event_id,
    }


def test_evidence_inspector_shows_confidence_correlation_and_provenance() -> None:
    item = event("map.camera.frame", 10, evidence=True)
    inspected = EvidenceInspector().inspect(item)
    assert inspected["confidence"] == Confidence(1).value
    assert inspected["evidence"][0]["reference"] == "file:///frame.jpg"
    assert inspected["provenance"]["clock_id"] == "clock"


def test_replay_workbench_renders_local_interactive_artifact(tmp_path) -> None:
    timeline = UnifiedTimeline((event("map.usb.connected", 10),))
    workbench = ReplayWorkbench(
        timeline,
        health={"USB": ComponentHealth(ComponentStatus.HEALTHY)},
        buffer_state={"camera": {"items": 1}},
        compute_state={"mode": "normal"},
    )
    target = workbench.write(tmp_path / "replay.html")
    content = target.read_text(encoding="utf-8")
    assert "MAP Replay Workbench" in content
    assert "map.usb.connected" in content
    assert "Evidence Inspector" in content
    assert '"status":"healthy"' in content


def test_health_view_uses_latest_normalized_runtime_status() -> None:
    health_event = EventEnvelope.new(
        timestamp=TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), 1, "clock"),
        source="map.runtime",
        type="map.health.status",
        session_id="session",
        payload={"component": "camera", "status": "degraded", "message": "slow"},
    )
    assert latest_health((health_event,))["camera"] == ComponentHealth(
        ComponentStatus.DEGRADED, "slow"
    )
