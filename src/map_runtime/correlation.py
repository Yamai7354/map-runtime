"""Temporal correlation without replacing or mutating source observations."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from map_runtime.buffers import RingBuffer
from map_runtime.contracts import Confidence, EventEnvelope, EvidenceReference
from map_runtime.preservation import EvidenceWindowManager, MarkRequest


@dataclass(frozen=True, slots=True)
class CorrelationRule:
    name: str
    required_event_types: tuple[str, ...]
    result_event_type: str
    window_seconds: float

    def __post_init__(self) -> None:
        if not self.name or not self.required_event_types or not self.result_event_type:
            raise ValueError("correlation rule fields are required")
        if self.window_seconds <= 0:
            raise ValueError("window_seconds must be positive")


@dataclass(frozen=True, slots=True)
class ConfidenceContribution:
    event_id: str
    confidence: Confidence
    weight: float = 1.0

    def __post_init__(self) -> None:
        if self.weight <= 0:
            raise ValueError("confidence weight must be positive")


@dataclass(frozen=True, slots=True)
class ConfidenceAggregate:
    confidence: Confidence
    contributions: tuple[ConfidenceContribution, ...]


class ConfidenceAggregator:
    def aggregate(self, contributions: tuple[ConfidenceContribution, ...]) -> ConfidenceAggregate:
        if not contributions:
            raise ValueError("at least one confidence contribution is required")
        total_weight = sum(item.weight for item in contributions)
        value = sum(item.confidence.value * item.weight for item in contributions) / total_weight
        return ConfidenceAggregate(Confidence(value), contributions)


class TemporalCorrelator:
    def correlate(
        self, events: tuple[EventEnvelope, ...], rule: CorrelationRule
    ) -> EventEnvelope | None:
        if not events:
            return None
        ordered = tuple(sorted(events, key=lambda item: item.timestamp.monotonic_ns))
        selected: list[EventEnvelope] = []
        cursor = 0
        for event_type in rule.required_event_types:
            match = next(
                (event for event in ordered[cursor:] if event.event_type == event_type),
                None,
            )
            if match is None:
                return None
            selected.append(match)
            cursor = ordered.index(match) + 1
        span_ns = selected[-1].timestamp.monotonic_ns - selected[0].timestamp.monotonic_ns
        if span_ns > int(rule.window_seconds * 1_000_000_000):
            return None
        aggregate = ConfidenceAggregator().aggregate(
            tuple(ConfidenceContribution(event.event_id, event.confidence) for event in selected)
        )
        correlation_id = f"corr_{uuid4().hex}"
        evidence = tuple(
            EvidenceReference(
                "event",
                event.event_id,
                metadata={"event_type": event.event_type},
            )
            for event in selected
        )
        return EventEnvelope.new(
            timestamp=selected[-1].timestamp,
            source="map.temporal-correlator",
            type=rule.result_event_type,
            session_id=selected[-1].session_id,
            confidence=aggregate.confidence.value,
            evidence=evidence,
            correlation_id=correlation_id,
            payload={
                "rule": rule.name,
                "observation_event_ids": [event.event_id for event in selected],
            },
            metadata={"record_kind": "interpretation"},
        )


@dataclass(frozen=True, slots=True)
class Transition:
    from_state: str
    event_type: str
    to_state: str


@dataclass(frozen=True, slots=True)
class StateResult:
    previous_state: str
    current_state: str
    accepted: bool
    expected_event_types: tuple[str, ...]
    divergence: str | None = None


class ExpectationStateMachine:
    def __init__(self, initial_state: str, transitions: tuple[Transition, ...]) -> None:
        if not initial_state:
            raise ValueError("initial state is required")
        self.state = initial_state
        self.transitions = transitions

    def process(self, event: EventEnvelope) -> StateResult:
        candidates = tuple(item for item in self.transitions if item.from_state == self.state)
        match = next((item for item in candidates if item.event_type == event.event_type), None)
        previous = self.state
        if match is None:
            expected = tuple(item.event_type for item in candidates)
            return StateResult(
                previous,
                self.state,
                False,
                expected,
                f"unexpected {event.event_type} while in {self.state}",
            )
        self.state = match.to_state
        expected = tuple(
            item.event_type for item in self.transitions if item.from_state == self.state
        )
        return StateResult(previous, self.state, True, expected)


class EventTriggeredPreserver:
    def __init__(
        self,
        *,
        significant_event_types: frozenset[str],
        before_seconds: float = 30.0,
        after_seconds: float = 15.0,
    ) -> None:
        self.significant_event_types = significant_event_types
        self.windows = EvidenceWindowManager(
            before_seconds=before_seconds, after_seconds=after_seconds
        )

    def preserve(
        self,
        event: EventEnvelope,
        buffers: tuple[RingBuffer[object], ...],
    ) -> MarkRequest | None:
        if event.event_type not in self.significant_event_types:
            return None
        request = self.windows.mark(event.timestamp, reason=f"event:{event.event_type}")
        for buffer in buffers:
            self.windows.apply_existing(buffer, request)
        return request
