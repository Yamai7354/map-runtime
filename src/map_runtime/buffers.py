"""Bounded sensory buffers with ordinary eviction and evidence pinning."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from map_runtime.contracts import TimelinePoint


@dataclass(slots=True)
class BufferItem[T]:
    item_id: str
    timestamp: TimelinePoint
    value: T
    size_bytes: int
    pinned: bool = False


class RingBuffer[T]:
    def __init__(
        self,
        *,
        max_age_seconds: float | None = None,
        max_items: int | None = None,
        max_bytes: int | None = None,
    ) -> None:
        if all(limit is None for limit in (max_age_seconds, max_items, max_bytes)):
            raise ValueError("at least one retention limit is required")
        if any(
            limit is not None and limit <= 0 for limit in (max_age_seconds, max_items, max_bytes)
        ):
            raise ValueError("retention limits must be positive")
        self.max_age_ns = int(max_age_seconds * 1_000_000_000) if max_age_seconds else None
        self.max_items = max_items
        self.max_bytes = max_bytes
        self._items: deque[BufferItem[T]] = deque()
        self.total_bytes = 0

    def append(self, item: BufferItem[T]) -> tuple[BufferItem[T], ...]:
        if item.size_bytes < 0:
            raise ValueError("size_bytes cannot be negative")
        self._items.append(item)
        self.total_bytes += item.size_bytes
        return self._evict(item.timestamp.monotonic_ns)

    def pin(self, item_id: str) -> None:
        item = self.get(item_id)
        item.pinned = True

    def unpin(self, item_id: str) -> None:
        item = self.get(item_id)
        item.pinned = False

    def get(self, item_id: str) -> BufferItem[T]:
        for item in self._items:
            if item.item_id == item_id:
                return item
        raise KeyError(item_id)

    def items(self) -> tuple[BufferItem[T], ...]:
        return tuple(self._items)

    def window(self, start_ns: int, end_ns: int) -> tuple[BufferItem[T], ...]:
        return tuple(
            item for item in self._items if start_ns <= item.timestamp.monotonic_ns <= end_ns
        )

    def _evict(self, now_ns: int) -> tuple[BufferItem[T], ...]:
        evicted: list[BufferItem[T]] = []
        while self._over_limit(now_ns):
            candidate = next((item for item in self._items if not item.pinned), None)
            if candidate is None:
                break
            self._items.remove(candidate)
            self.total_bytes -= candidate.size_bytes
            evicted.append(candidate)
        return tuple(evicted)

    def _over_limit(self, now_ns: int) -> bool:
        unpinned = [item for item in self._items if not item.pinned]
        if not unpinned:
            return False
        oldest = unpinned[0]
        return bool(
            (self.max_items is not None and len(self._items) > self.max_items)
            or (self.max_bytes is not None and self.total_bytes > self.max_bytes)
            or (
                self.max_age_ns is not None
                and now_ns - oldest.timestamp.monotonic_ns > self.max_age_ns
            )
        )


@dataclass(frozen=True, slots=True)
class TextEntry:
    stream_id: str
    timestamp: TimelinePoint
    text: str


class TextStreamBuffer(RingBuffer[TextEntry]):
    def append_text(self, entry_id: str, entry: TextEntry) -> tuple[BufferItem[TextEntry], ...]:
        return self.append(
            BufferItem(entry_id, entry.timestamp, entry, len(entry.text.encode("utf-8")))
        )
