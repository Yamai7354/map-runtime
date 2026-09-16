"""M0 in-process event transport."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from map_runtime.contracts import EventEnvelope
from map_runtime.ports import EventHandler


@dataclass(slots=True)
class _Subscription:
    bus: InMemoryEventBus
    event_type: str
    token: int
    source_id: str | None = None
    closed: bool = False

    def close(self) -> None:
        if not self.closed:
            self.bus._remove(self.event_type, self.token)
            self.closed = True


class InMemoryEventBus:
    """In-process bus with filters, failure isolation, and per-source ordering."""

    def __init__(self) -> None:
        self._handlers: dict[str, dict[int, tuple[_Subscription, EventHandler]]] = {}
        self._next_token = 0
        self._source_locks: dict[str, asyncio.Lock] = {}
        self.published = 0
        self.delivered = 0
        self.failed = 0

    def subscribe(
        self,
        event_type: str,
        handler: EventHandler,
        *,
        source_id: str | None = None,
    ) -> _Subscription:
        if not event_type:
            raise ValueError("event_type is required; use '*' for all events")
        self._next_token += 1
        subscription = _Subscription(self, event_type, self._next_token, source_id)
        self._handlers.setdefault(event_type, {})[self._next_token] = (subscription, handler)
        return subscription

    async def publish(self, event: EventEnvelope) -> None:
        lock = self._source_locks.setdefault(event.source_id, asyncio.Lock())
        async with lock:
            await self._publish_ordered(event)

    async def _publish_ordered(self, event: EventEnvelope) -> None:
        entries = [
            *self._handlers.get(event.type, {}).values(),
            *self._handlers.get("*", {}).values(),
        ]
        handlers = [
            handler
            for subscription, handler in entries
            if subscription.source_id in (None, event.source_id)
        ]
        self.published += 1
        results = await asyncio.gather(
            *(handler(event) for handler in tuple(handlers)),
            return_exceptions=True,
        )
        self.delivered += sum(not isinstance(result, BaseException) for result in results)
        self.failed += sum(isinstance(result, BaseException) for result in results)

    def _remove(self, event_type: str, token: int) -> None:
        handlers = self._handlers.get(event_type)
        if handlers is None:
            return
        handlers.pop(token, None)
        if not handlers:
            self._handlers.pop(event_type, None)
