"""Sensory/compute attention policy; this is not agent relevance or psychology."""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field, replace
from enum import StrEnum

from map_runtime.contracts import EventEnvelope


class SamplingMode(StrEnum):
    PAUSED = "paused"
    LOW = "low"
    NORMAL = "normal"
    BURST = "burst"


@dataclass(frozen=True, slots=True)
class ComputeInputs:
    cpu_usage: float
    gpu_usage: float
    buffer_pressure: float
    event_priority: float
    scene_activity: float
    unresolved_important_event: bool = False

    def __post_init__(self) -> None:
        values = (
            self.cpu_usage,
            self.gpu_usage,
            self.buffer_pressure,
            self.event_priority,
            self.scene_activity,
        )
        if any(value < 0.0 or value > 1.0 for value in values):
            raise ValueError("compute inputs must be normalized between 0 and 1")


@dataclass(frozen=True, slots=True)
class ComputeDecision:
    mode: SamplingMode
    retain_raw_evidence: bool
    model_budget: float
    reason: str


class ComputeGovernor:
    def decide(self, inputs: ComputeInputs) -> ComputeDecision:
        pressure = max(inputs.cpu_usage, inputs.gpu_usage, inputs.buffer_pressure)
        retain = inputs.unresolved_important_event
        if pressure >= 0.95:
            return ComputeDecision(SamplingMode.PAUSED, retain, 0.0, "critical resource pressure")
        if pressure >= 0.8:
            return ComputeDecision(SamplingMode.LOW, retain, 0.2, "high resource pressure")
        if inputs.scene_activity >= 0.6 or inputs.event_priority >= 0.7:
            return ComputeDecision(SamplingMode.BURST, retain, 1.0, "significant activity")
        if inputs.scene_activity <= 0.1 and inputs.event_priority <= 0.2:
            return ComputeDecision(SamplingMode.LOW, retain, 0.25, "idle scene")
        return ComputeDecision(SamplingMode.NORMAL, retain, 0.6, "ordinary activity")


@dataclass(order=True, slots=True)
class _DebtItem:
    sort_key: tuple[int, int]
    event: EventEnvelope = field(compare=False)
    preserved: bool = field(default=True, compare=False)


class AttentionDebtQueue:
    def __init__(self) -> None:
        self._items: list[_DebtItem] = []
        self._sequence = 0

    def defer(self, event: EventEnvelope, *, priority: int = 0) -> None:
        self._sequence += 1
        queued = replace(
            event,
            metadata={**event.metadata, "attention_status": "NEEDS_REVIEW"},
        )
        heapq.heappush(self._items, _DebtItem((-priority, self._sequence), queued))

    def next(self) -> EventEnvelope | None:
        if not self._items:
            return None
        event = heapq.heappop(self._items).event
        return replace(
            event,
            metadata={**event.metadata, "attention_status": "IN_REVIEW"},
        )

    def __len__(self) -> int:
        return len(self._items)
