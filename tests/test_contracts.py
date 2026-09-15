import json
from datetime import datetime, timezone

import pytest

from map_runtime.contracts import (
    Confidence,
    EventEnvelope,
    EvidenceReference,
    MediaReference,
    RegionOfInterest,
    TimelinePoint,
    TimeRange,
)


def test_event_envelope_preserves_canonical_fields() -> None:
    timestamp = TimelinePoint(
        wall_time=datetime(2026, 9, 15, 12, 0, tzinfo=timezone.utc),
        monotonic_ns=123,
    )

    event = EventEnvelope.new(
        timestamp=timestamp,
        source="test.source",
        type="test.observed",
        session_id="session-1",
        payload={"state": "ready"},
        confidence=0.75,
    )

    assert event.id.startswith("evt_")
    assert event.timestamp == timestamp
    assert event.confidence == Confidence(0.75)
    assert event.to_dict()["payload"] == {"state": "ready"}


@pytest.mark.parametrize("value", [-0.01, 1.01])
def test_confidence_rejects_values_outside_unit_interval(value: float) -> None:
    with pytest.raises(ValueError, match="confidence"):
        Confidence(value)


def test_timeline_requires_timezone_aware_wall_clock() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        TimelinePoint(datetime(2026, 9, 15), monotonic_ns=1)


def test_roi_must_fit_inside_normalized_frame() -> None:
    with pytest.raises(ValueError, match="frame bounds"):
        RegionOfInterest(x=0.8, y=0.1, width=0.3, height=0.2)


def test_event_with_nested_evidence_is_json_serializable() -> None:
    start = TimelinePoint(
        wall_time=datetime(2026, 9, 15, 12, 0, tzinfo=timezone.utc),
        monotonic_ns=100,
    )
    end = TimelinePoint(
        wall_time=datetime(2026, 9, 15, 12, 0, 1, tzinfo=timezone.utc),
        monotonic_ns=200,
    )
    time_range = TimeRange(start, end)
    media = MediaReference(
        uri="map-media://session-1/camera/chunk-1",
        media_type="video/mp4",
        time_range=time_range,
    )
    evidence = EvidenceReference(
        kind="camera.chunk",
        reference="chunk-1",
        time_range=time_range,
        media=media,
    )
    event = EventEnvelope.new(
        timestamp=end,
        source="test.camera",
        type="camera.changed",
        session_id="session-1",
        evidence=(evidence,),
    )

    encoded = json.dumps(event.to_dict())

    assert "map-media://session-1/camera/chunk-1" in encoded
