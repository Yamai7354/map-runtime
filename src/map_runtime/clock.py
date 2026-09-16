"""Canonical session clock shared by every MAP source."""

from __future__ import annotations

from datetime import UTC, datetime
from time import monotonic_ns
from uuid import uuid4

from map_runtime.contracts import TimelinePoint


class RuntimeClock:
    def __init__(self, clock_id: str | None = None) -> None:
        self.clock_id = clock_id or f"map.clock.{uuid4().hex}"

    def now(self) -> TimelinePoint:
        return TimelinePoint(datetime.now(UTC), monotonic_ns(), self.clock_id)
