"""Small M0 runtime proving source-to-consumer flow."""

from __future__ import annotations

from typing import Self

from map_runtime.bus import InMemoryEventBus
from map_runtime.plugins import PluginRegistry
from map_runtime.ports import Consumer, Source, Subscription


class MapRuntime:
    def __init__(self, *, bus: InMemoryEventBus | None = None) -> None:
        self.bus = bus or InMemoryEventBus()
        self.plugins = PluginRegistry()
        self._sources: list[Source] = []
        self._consumers: list[Consumer] = []
        self._subscriptions: list[Subscription] = []
        self._started = False

    def register_source(self, source: Source) -> None:
        self.plugins.register(source.manifest)
        self._sources.append(source)

    def register_consumer(self, consumer: Consumer) -> None:
        self.plugins.register(consumer.manifest)
        self._consumers.append(consumer)

    async def start(self) -> None:
        if self._started:
            raise RuntimeError("MAP Runtime is already started")
        for consumer in self._consumers:
            for event_type in consumer.event_types:
                self._subscriptions.append(self.bus.subscribe(event_type, consumer.handle))
        self._started = True
        for source in self._sources:
            await source.initialize({})
            await source.start(self.bus.publish)

    async def stop(self) -> None:
        if not self._started:
            return
        for source in reversed(self._sources):
            try:
                await source.stop()
            finally:
                await source.dispose()
        for subscription in self._subscriptions:
            subscription.close()
        self._subscriptions.clear()
        self._started = False

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.stop()
