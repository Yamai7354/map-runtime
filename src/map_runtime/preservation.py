"""Freeze-before-eviction and configurable manual evidence windows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from map_runtime.buffers import BufferItem, RingBuffer
from map_runtime.contracts import TimelinePoint, TimeRange


@dataclass(frozen=True, slots=True)
class MarkRequest:
    time_range: TimeRange
    reason: str


class EvidenceWindowManager:
    def __init__(self, *, before_seconds: float = 30.0, after_seconds: float = 15.0) -> None:
        if before_seconds < 0 or after_seconds < 0:
            raise ValueError("mark window durations cannot be negative")
        self.before_seconds = before_seconds
        self.after_seconds = after_seconds
        self._active: list[MarkRequest] = []

    def mark(self, now: TimelinePoint, *, reason: str = "manual mark") -> MarkRequest:
        request = MarkRequest(
            TimeRange(
                TimelinePoint(
                    now.wall_time - timedelta(seconds=self.before_seconds),
                    max(0, now.monotonic_ns - int(self.before_seconds * 1_000_000_000)),
                    now.clock_id,
                ),
                TimelinePoint(
                    now.wall_time + timedelta(seconds=self.after_seconds),
                    now.monotonic_ns + int(self.after_seconds * 1_000_000_000),
                    now.clock_id,
                ),
            ),
            reason,
        )
        self._active.append(request)
        return request

    def handle_shortcut(self, shortcut: str, now: TimelinePoint) -> MarkRequest | None:
        if shortcut.casefold() != "ctrl+shift+m":
            return None
        return self.mark(now)

    def apply_existing(self, buffer: RingBuffer[object], request: MarkRequest) -> tuple[str, ...]:
        pinned: list[str] = []
        for item in buffer.window(
            request.time_range.start.monotonic_ns,
            request.time_range.end.monotonic_ns,
        ):
            buffer.pin(item.item_id)
            pinned.append(item.item_id)
        return tuple(pinned)

    def observe(self, buffer: RingBuffer[object], item: BufferItem[object]) -> bool:
        matched = any(
            request.time_range.start.monotonic_ns
            <= item.timestamp.monotonic_ns
            <= request.time_range.end.monotonic_ns
            for request in self._active
        )
        if matched:
            buffer.pin(item.item_id)
        self._active = [
            request
            for request in self._active
            if request.time_range.end.monotonic_ns >= item.timestamp.monotonic_ns
        ]
        return matched
