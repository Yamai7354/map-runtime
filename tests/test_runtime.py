import asyncio

import pytest

from map_runtime.demo import RecordingConsumer, SyntheticSource
from map_runtime.bus import InMemoryEventBus
from map_runtime.contracts import EventEnvelope, TimelinePoint
from map_runtime.plugins import DuplicatePluginError
from map_runtime.runtime import MapRuntime
from datetime import datetime, timezone


def test_fake_source_reaches_fake_consumer() -> None:
    async def scenario() -> tuple[SyntheticSource, RecordingConsumer, MapRuntime]:
        runtime = MapRuntime()
        source = SyntheticSource(session_id="acceptance-session")
        consumer = RecordingConsumer()
        runtime.register_source(source)
        runtime.register_consumer(consumer)

        async with runtime:
            assert len(runtime.plugins.manifests()) == 2

        return source, consumer, runtime

    source, consumer, runtime = asyncio.run(scenario())

    assert source.stopped is True
    assert len(consumer.events) == 1
    assert consumer.events[0].session_id == "acceptance-session"
    assert consumer.events[0].type == "map.demo.observed"
    assert len(runtime.plugins.manifests()) == 2


def test_duplicate_plugin_names_are_rejected() -> None:
    runtime = MapRuntime()
    runtime.register_source(SyntheticSource())

    with pytest.raises(DuplicatePluginError, match="already registered"):
        runtime.register_source(SyntheticSource())


def test_closed_wildcard_subscription_stops_delivery() -> None:
    async def scenario() -> list[EventEnvelope]:
        bus = InMemoryEventBus()
        received: list[EventEnvelope] = []

        async def record(event: EventEnvelope) -> None:
            received.append(event)

        subscription = bus.subscribe("*", record)
        event = EventEnvelope.new(
            timestamp=TimelinePoint(
                datetime(2026, 9, 15, tzinfo=timezone.utc), monotonic_ns=1
            ),
            source="test.source",
            type="test.event",
            session_id="session-1",
        )
        await bus.publish(event)
        subscription.close()
        await bus.publish(event)
        return received

    assert len(asyncio.run(scenario())) == 1
