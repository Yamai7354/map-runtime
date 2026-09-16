from datetime import UTC, datetime, timedelta

import pytest

from map_runtime.buffers import BufferItem, RingBuffer
from map_runtime.contracts import EventEnvelope, TimelinePoint
from map_runtime.correlation import (
    ConfidenceAggregator,
    ConfidenceContribution,
    CorrelationRule,
    EventTriggeredPreserver,
    ExpectationStateMachine,
    TemporalCorrelator,
    Transition,
)


def event(event_type: str, second: int, confidence: float = 1.0) -> EventEnvelope:
    return EventEnvelope.new(
        timestamp=TimelinePoint(
            datetime(2026, 9, 16, tzinfo=UTC) + timedelta(seconds=second),
            second * 1_000_000_000,
            "clock",
        ),
        source="source",
        type=event_type,
        session_id="session",
        confidence=confidence,
    )


def test_temporal_correlator_preserves_observations_and_builds_interpretation() -> None:
    observations = (
        event("hand.touch", 1, 0.8),
        event("map.usb.disconnected", 2, 0.9),
        event("map.usb.connected", 4, 1.0),
        event("map.serial.message", 5, 0.7),
    )
    rule = CorrelationRule(
        "device-reset",
        (
            "hand.touch",
            "map.usb.disconnected",
            "map.usb.connected",
            "map.serial.message",
        ),
        "map.device.reset",
        10,
    )
    result = TemporalCorrelator().correlate(observations, rule)
    assert result is not None
    assert result.event_type == "map.device.reset"
    assert result.metadata["record_kind"] == "interpretation"
    assert result.payload["observation_event_ids"] == [item.event_id for item in observations]
    assert [item.reference for item in result.evidence_refs] == [
        item.event_id for item in observations
    ]
    assert [item.event_type for item in observations] == [
        "hand.touch",
        "map.usb.disconnected",
        "map.usb.connected",
        "map.serial.message",
    ]


def test_temporal_correlator_rejects_incomplete_or_too_slow_sequences() -> None:
    rule = CorrelationRule("reset", ("lost", "returned"), "reset", 2)
    assert TemporalCorrelator().correlate((event("lost", 1),), rule) is None
    assert TemporalCorrelator().correlate((event("lost", 1), event("returned", 5)), rule) is None


def test_confidence_aggregation_keeps_conflicting_contributions() -> None:
    first, second = event("one", 1, 0.9), event("two", 2, 0.1)
    result = ConfidenceAggregator().aggregate(
        (
            ConfidenceContribution(first.event_id, first.confidence, 3),
            ConfidenceContribution(second.event_id, second.confidence, 1),
        )
    )
    assert result.confidence.value == pytest.approx(0.7)
    assert len(result.contributions) == 2


def test_expectation_state_machine_advances_and_reports_divergence() -> None:
    machine = ExpectationStateMachine(
        "RESETTING",
        (
            Transition("RESETTING", "map.usb.disconnected", "USB_LOST"),
            Transition("USB_LOST", "map.usb.connected", "USB_RETURNED"),
            Transition("USB_RETURNED", "map.serial.message", "READY"),
        ),
    )
    first = machine.process(event("map.usb.disconnected", 1))
    assert first.accepted and first.current_state == "USB_LOST"
    divergence = machine.process(event("map.serial.message", 2))
    assert not divergence.accepted
    assert divergence.expected_event_types == ("map.usb.connected",)


def test_significant_event_pins_pre_event_evidence() -> None:
    buffer: RingBuffer[object] = RingBuffer(max_items=2)
    prior = BufferItem[object]("prior", event("frame", 5).timestamp, object(), 1)
    buffer.append(prior)
    preserver = EventTriggeredPreserver(
        significant_event_types=frozenset({"map.device.reset"}),
        before_seconds=10,
        after_seconds=5,
    )
    request = preserver.preserve(event("map.device.reset", 10), (buffer,))
    assert request is not None
    assert buffer.get("prior").pinned
