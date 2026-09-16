import asyncio
import shutil
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from map_runtime.api import ProviderCompatibilityError, require_compatible
from map_runtime.camera import OpenCVCameraSource
from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    Capability,
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    EventEnvelope,
    PluginManifest,
    SpeechSynthesisRequest,
    TimelinePoint,
    TimeRange,
)
from map_runtime.device_sources import UsbDevice, UsbDeviceSource
from map_runtime.event_store import (
    EventStoreCorruptionError,
    EventStoreUnavailableError,
    SQLiteEventStore,
)
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.reasoning import MultimodalContextAssembler
from map_runtime.security import PermissionDeniedError, PermissionPolicy
from map_runtime.speech import ChatterboxTurboProvider, ChatterboxVoiceProfile
from map_runtime.stream_sources import MicrophoneSource


def event(event_type: str = "test.event") -> EventEnvelope:
    return EventEnvelope.new(
        timestamp=TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), 1, "clock"),
        source="test",
        type=event_type,
        session_id="session",
    )


def test_plugin_api_mismatch_fails_clearly() -> None:
    manifest = PluginManifest(
        "future.provider", "1.0.0", frozenset({ComponentRole.SOURCE}), api_version=2
    )
    with pytest.raises(ProviderCompatibilityError, match="uses plugin API v2"):
        require_compatible(manifest)


def test_network_and_shell_require_explicit_permission_grants() -> None:
    manifest = PluginManifest(
        "active.provider",
        "1.0.0",
        frozenset({ComponentRole.OUTPUT}),
        frozenset({Capability.NETWORK_OUTBOUND, Capability.EXECUTE_SHELL}),
    )
    with pytest.raises(PermissionDeniedError, match="explicit capability"):
        PermissionPolicy().require(manifest)
    PermissionPolicy(frozenset(manifest.capabilities)).require(manifest)


def test_media_store_rejects_write_under_disk_pressure(tmp_path: Path, monkeypatch) -> None:
    usage = shutil._ntuple_diskusage(total=100, used=95, free=5)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)
    store = FilesystemMediaStore(tmp_path, min_free_bytes=10)
    point = TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), 1)
    with pytest.raises(OSError, match="disk pressure"):
        asyncio.run(
            store.put(b"content", media_type="application/octet-stream", time_range=TimeRange(point, point))
        )


def test_partial_event_store_corruption_has_a_specific_error(tmp_path: Path) -> None:
    async def scenario() -> None:
        path = tmp_path / "events.sqlite3"
        store = SQLiteEventStore(path)
        item = event()
        await store.append(item)
        store._db.execute("UPDATE events SET event_json = ? WHERE event_id = ?", ("{bad", item.event_id))
        store._db.commit()
        with pytest.raises(EventStoreCorruptionError, match="invalid event record"):
            await store.query()
        store.close()

    asyncio.run(scenario())


def test_unavailable_sqlite_path_fails_clearly(tmp_path: Path) -> None:
    directory = tmp_path / "events.sqlite3"
    directory.mkdir()
    with pytest.raises(EventStoreUnavailableError, match="cannot open SQLite event store"):
        SQLiteEventStore(directory)


def test_kgk_failure_is_reported_without_blocking_context() -> None:
    class FailedKnowledge:
        async def search(self, query, *, limit=10):
            raise ConnectionError("offline")

        async def promote(self, promotion):
            raise ConnectionError("offline")

    context = asyncio.run(MultimodalContextAssembler(FailedKnowledge()).assemble(event(), (event(),)))
    assert context.relevant_knowledge == ()
    assert "knowledge provider unavailable" in context.uncertainty[0]


def test_camera_capture_recovers_after_removal(tmp_path: Path) -> None:
    class Capture:
        def release(self):
            pass

    class RecoveringCamera(OpenCVCameraSource):
        attempts = 0
        opens = 0

        def open(self):
            self.opens += 1
            self._capture = Capture()
            self._status = ComponentHealth(ComponentStatus.HEALTHY, "opened")
            return SimpleNamespace(width=1, height=1, fps=1.0)

        async def capture_one(self):
            if self._capture is None:
                self.open()
            self.attempts += 1
            if self.attempts == 1:
                raise RuntimeError("removed")
            self._status = ComponentHealth(ComponentStatus.HEALTHY, "recovered")
            return event("map.camera.frame")

    async def scenario() -> None:
        source = RecoveringCamera(
            "session",
            RuntimeClock("clock"),
            FilesystemMediaStore(tmp_path / "media"),
            reconnect_seconds=0.001,
        )
        received = []

        async def publish(item):
            received.append(item)

        await source.start(publish)
        for _ in range(50):
            if received:
                break
            await asyncio.sleep(0.002)
        assert received[0].event_type == "map.camera.frame"
        assert source.opens >= 2
        assert (await source.health()).status == ComponentStatus.HEALTHY
        await source.stop()

    asyncio.run(scenario())


def test_microphone_capture_loop_recovers_after_device_failure(tmp_path: Path) -> None:
    class RecoveringMicrophone(MicrophoneSource):
        attempts = 0

        async def capture_one(self):
            await asyncio.sleep(0)
            self.attempts += 1
            if self.attempts == 1:
                raise RuntimeError("microphone removed")
            self._status = ComponentHealth(ComponentStatus.HEALTHY, "recovered")
            return event("map.microphone.chunk")

    async def scenario() -> None:
        source = RecoveringMicrophone(
            "session", RuntimeClock("clock"), FilesystemMediaStore(tmp_path / "media")
        )
        received = []

        async def publish(item):
            received.append(item)

        await source.start(publish)
        for _ in range(80):
            if received:
                break
            await asyncio.sleep(0.01)
        assert received[0].event_type == "map.microphone.chunk"
        assert (await source.health()).status == ComponentStatus.HEALTHY
        await source.stop()

    asyncio.run(scenario())


def test_usb_monitor_recovers_after_scan_failure() -> None:
    device = UsbDevice("COM5", "XIAO", "hwid", 0x303A, 0x1001, "serial")

    class RecoveringUsb(UsbDeviceSource):
        scans = 0

        def scan(self):
            self.scans += 1
            if self.scans == 2:
                raise OSError("USB enumeration failed")
            return (device,)

    async def scenario() -> None:
        source = RecoveringUsb("session", RuntimeClock("clock"), poll_seconds=0.001)

        async def publish(item):
            del item

        await source.initialize({})
        await source.start(publish)
        for _ in range(50):
            if source.scans >= 3 and (await source.health()).status == ComponentStatus.HEALTHY:
                break
            await asyncio.sleep(0.002)
        assert source.scans >= 3
        assert (await source.health()).status == ComponentStatus.HEALTHY
        await source.stop()

    asyncio.run(scenario())


def test_speech_failure_degrades_only_speech_provider(tmp_path: Path) -> None:
    class FailedModel:
        sr = 24_000

        def generate(self, *args, **kwargs):
            raise RuntimeError("GPU unavailable")

    class FailedProvider(ChatterboxTurboProvider):
        @staticmethod
        def _set_seed(seed):
            del seed

    async def scenario() -> None:
        profile = ChatterboxVoiceProfile("voice", None, seed=9)
        provider = FailedProvider(
            FilesystemMediaStore(tmp_path / "media"),
            {"voice": profile},
            default_profile_id="voice",
            model_factory=lambda _: FailedModel(),
        )
        await provider.initialize()
        with pytest.raises(RuntimeError, match="GPU unavailable"):
            await provider.synthesize(SpeechSynthesisRequest(text="hello"))
        assert (await provider.health()).status == ComponentStatus.DEGRADED

    asyncio.run(scenario())
