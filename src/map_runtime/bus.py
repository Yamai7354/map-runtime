"""M0 in-process event transport."""

from __future__ import annotations

from dataclasses import dataclass

from map_runtime.contracts import EventEnvelope
from map_runtime.ports import EventHandler


@dataclass(slots=True)
class _Subscription:
    bus: "InMemoryEventBus"
    event_type: str
    token: int
    closed: bool = False

    def close(self) -> None:
        if not self.closed:
            self.bus._remove(self.event_type, self.token)
            self.closed = True


class InMemoryEventBus:
    """Deterministic M0 bus; bounded queues and isolation arrive in M1."""

    def __init__(self) -> None:
        self._handlers: dict[str, dict[int, EventHandler]] = {}
        self._next_token = 0

    def subscribe(self, event_type: str, handler: EventHandler) -> _Subscription:
        if not event_type:
            raise ValueError("event_type is required; use '*' for all events")
        self._next_token += 1
        self._handlers.setdefault(event_type, {})[self._next_token] = handler
        return _Subscription(self, event_type, self._next_token)

    async def publish(self, event: EventEnvelope) -> None:
        handlers = [
            *self._handlers.get(event.type, {}).values(),
            *self._handlers.get("*", {}).values(),
        ]
        for handler in tuple(handlers):
            await handler(event)

    def _remove(self, event_type: str, token: int) -> None:
        handlers = self._handlers.get(event_type)
        if handlers is None:
            return
        handlers.pop(token, None)
        if not handlers:
            self._handlers.pop(event_type, None)
