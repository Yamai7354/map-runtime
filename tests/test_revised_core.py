import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from map_runtime.buffers import BufferItem, RingBuffer, TextEntry, TextStreamBuffer
from map_runtime.bus import InMemoryEventBus
from map_runtime.clock import RuntimeClock
from map_runtime.config import ConfigurationError, RuntimeConfig
from map_runtime.contracts import (
    ComponentHealth,
    ComponentStatus,
    EventEnvelope,
    TimelinePoint,
    TimeRange,
)
from map_runtime.device_sources import SerialSource
from map_runtime.event_store import SQLiteEventStore
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.preservation import EvidenceWindowManager
from map_runtime.sessions import SessionManager


def _point(ns: int) -> TimelinePoint:
    return TimelinePoint(
        datetime(2026, 9, 16, tzinfo=UTC) + timedelta(microseconds=ns / 1000), ns, "test"
    )


def _event(*, source: str = "camera", event_type: str = "observed", ns: int = 10) -> EventEnvelope:
    return EventEnvelope.new(
        timestamp=_point(ns),
        source=source,
        type=event_type,
        session_id="session-1",
        payload={"ok": True},
        metadata={"priority": "normal"},
        confidence=0.8,
        correlation_id="correlation-1",
    )


def test_revised_event_envelope_uses_canonical_names_and_round_trips() -> None:
    event = _event()
    serialized = event.to_dict()
    assert {
        "event_id",
        "session_id",
        "timestamp",
        "source_id",
        "event_type",
        "payload",
        "confidence",
        "evidence_refs",
        "metadata",
    }.issubset(serialized)
    assert EventEnvelope.from_dict(json.loads(json.dumps(serialized))) == event


def test_bus_filters_sources_and_isolates_failed_subscribers() -> None:
    async def scenario() -> None:
        bus = InMemoryEventBus()
        received: list[str] = []

        async def good(event: EventEnvelope) -> None:
            received.append(event.event_id)

        async def bad(event: EventEnvelope) -> None:
            del event
            raise RuntimeError("subscriber failed")

        bus.subscribe("observed", good, source_id="camera")
        bus.subscribe("observed", bad)
        await bus.publish(_event())
        await bus.publish(_event(source="serial", ns=11))
        assert len(received) == 1
        assert (bus.published, bus.delivered, bus.failed) == (2, 1, 2)

    asyncio.run(scenario())


def test_config_validates_before_devices_and_redacts_secrets(tmp_path) -> None:
    config_path = tmp_path / "map.toml"
    config_path.write_text(
        'version = 1\nsession_root = "sessions"\n[plugins.camera]\napi_token = "private"\n'
        '[[sources]]\ntype = "camera"\ndevice_index = 0\n',
        encoding="utf-8",
    )
    config = RuntimeConfig.load(config_path)
    assert config.session_root == (tmp_path / "sessions").resolve()
    assert config.redacted()["plugins"]["camera"]["api_token"] == "***"

    config_path.write_text(
        'version = 1\nsession_root = "sessions"\n[[sources]]\n', encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match=r"sources\[0\]\.type"):
        RuntimeConfig.load(config_path)


def test_session_manifest_tracks_source_join_leave_and_end(tmp_path) -> None:
    manager = SessionManager(tmp_path)
    manifest = manager.start(session_id="session-fixed")
    manager.add_source("camera")
    manager.remove_source("camera")
    ended = manager.end()
    saved = json.loads(
        (tmp_path / manifest.session_id / "session.json").read_text(encoding="utf-8")
    )
    assert ended.ended_at is not None
    assert saved["session_id"] == "session-fixed"
    assert saved["sources"] == []


def test_ring_buffer_evicts_by_count_and_preserves_pins() -> None:
    buffer: RingBuffer[str] = RingBuffer(max_items=2)
    buffer.append(BufferItem("one", _point(1), "one", 3))
    buffer.append(BufferItem("two", _point(2), "two", 3))
    buffer.pin("one")
    evicted = buffer.append(BufferItem("three", _point(3), "three", 5))
    assert [item.item_id for item in evicted] == ["two"]
    assert [item.item_id for item in buffer.items()] == ["one", "three"]


def test_text_buffer_preserves_structured_lines() -> None:
    buffer = TextStreamBuffer(max_bytes=8)
    buffer.append_text("one", TextEntry("COM5", _point(1), "abc"))
    buffer.append_text("two", TextEntry("COM5", _point(2), "defghi"))
    assert [item.item_id for item in buffer.items()] == ["two"]


def test_manual_mark_pins_existing_and_future_evidence() -> None:
    buffer: RingBuffer[object] = RingBuffer(max_items=2)
    manager = EvidenceWindowManager(before_seconds=30, after_seconds=15)
    prior = BufferItem[object]("prior", _point(90_000_000_000), object(), 1)
    buffer.append(prior)
    request = manager.mark(_point(100_000_000_000))
    assert manager.apply_existing(buffer, request) == ("prior",)
    future = BufferItem[object]("future", _point(110_000_000_000), object(), 1)
    buffer.append(future)
    assert manager.observe(buffer, future)
    buffer.append(BufferItem("newest", _point(120_000_000_000), object(), 1))
    assert {item.item_id for item in buffer.items()} == {"prior", "future"}


def test_filesystem_media_store_and_time_window_lookup(tmp_path) -> None:
    async def scenario() -> None:
        store = FilesystemMediaStore(tmp_path)
        interval = TimeRange(_point(10), _point(20))
        reference = await store.put(b"frame", media_type="image/jpeg", time_range=interval)
        assert await store.read(reference) == b"frame"
        match = store.query(15, 16)[0]
        assert match.sha256 == reference.sha256
        assert match.time_range == interval
        assert store.query(21, 30) == ()

    asyncio.run(scenario())


def test_sqlite_event_store_queries_and_preserved_retention(tmp_path) -> None:
    async def scenario() -> None:
        path = tmp_path / "events.sqlite3"
        store = SQLiteEventStore(path)
        camera = _event(ns=10)
        serial = _event(source="serial", event_type="device.state", ns=20)
        await store.append(camera)
        await store.append(serial)
        assert await store.query(source_id="camera") == (camera,)
        assert await store.query(event_type="device.state", min_confidence=0.7) == (serial,)
        store.preserve(camera.event_id, pinned=True)
        assert store.apply_retention(session_id="session-1") == 1
        assert await store.query() == (camera,)
        store.close()

    asyncio.run(scenario())


def test_runtime_clock_uses_one_declared_clock_id() -> None:
    clock = RuntimeClock("session-clock")
    assert clock.now().clock_id == clock.now().clock_id == "session-clock"


def test_serial_source_recovers_when_port_is_missing_at_startup(tmp_path) -> None:
    del tmp_path

    class FakePort:
        def readline(self) -> bytes:
            return b""

        def close(self) -> None:
            pass

    class RetrySerialSource(SerialSource):
        attempts = 0

        def _open(self) -> None:
            self.attempts += 1
            if self.attempts == 1:
                raise OSError("missing")
            self._serial = FakePort()
            self._status = ComponentHealth(ComponentStatus.HEALTHY, "recovered")

    async def scenario() -> None:
        source = RetrySerialSource("session", RuntimeClock("clock"), "COM5", reconnect_seconds=0.01)
        events: list[EventEnvelope] = []

        async def publish(event: EventEnvelope) -> None:
            events.append(event)

        await source.initialize({})
        await source.start(publish)
        for _ in range(20):
            if events:
                break
            await asyncio.sleep(0.01)
        assert events[0].event_type == "map.serial.reconnected"
        assert (await source.health()).status == ComponentStatus.HEALTHY
        await source.stop()

    asyncio.run(scenario())
