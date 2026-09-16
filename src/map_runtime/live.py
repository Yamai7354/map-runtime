"""Real-device runtime composition used by the live smoke command."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Self

from map_runtime.bus import InMemoryEventBus
from map_runtime.camera import OpenCVCameraSource
from map_runtime.clock import RuntimeClock
from map_runtime.config import RuntimeConfig
from map_runtime.contracts import ComponentHealth, ComponentStatus, EventEnvelope
from map_runtime.device_sources import SerialSource, UsbDeviceSource
from map_runtime.event_store import SQLiteEventStore
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.ports import SourceProvider
from map_runtime.screen import ScreenCaptureSource
from map_runtime.sessions import SessionManager
from map_runtime.stream_sources import MicrophoneSource, TerminalSource


class LiveRuntime:
    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config
        self.sessions = SessionManager(config.session_root)
        manifest = self.sessions.start()
        self.clock = RuntimeClock(f"map.session.{manifest.session_id}")
        self.bus = InMemoryEventBus()
        self.media_store = FilesystemMediaStore(self.sessions.session_dir / "media")
        self.event_store = SQLiteEventStore(self.sessions.session_dir / "events.sqlite3")
        self.sources: list[tuple[SourceProvider, dict[str, Any]]] = []
        self.health: dict[str, ComponentHealth] = {
            "Event Bus": ComponentHealth(ComponentStatus.HEALTHY)
        }
        self._subscription = self.bus.subscribe("*", self.event_store.append)
        self._build_sources(manifest.session_id)

    def _build_sources(self, session_id: str) -> None:
        for index, settings in enumerate(self.config.sources):
            source_type = settings["type"]
            source_settings = {key: value for key, value in settings.items() if key != "type"}
            if source_type == "camera":
                camera_source = OpenCVCameraSource(
                    session_id,
                    self.clock,
                    self.media_store,
                    device_index=int(source_settings.get("device_index", 0)),
                )
                self.sources.append((camera_source, source_settings))
            elif source_type == "serial":
                serial_source = SerialSource(
                    session_id,
                    self.clock,
                    port=str(source_settings.get("port", "")),
                )
                self.sources.append((serial_source, source_settings))
            elif source_type == "usb_serial":
                usb_source = UsbDeviceSource(session_id, self.clock)
                self.sources.append((usb_source, source_settings))
            elif source_type == "microphone":
                microphone_source = MicrophoneSource(session_id, self.clock, self.media_store)
                self.sources.append((microphone_source, source_settings))
            elif source_type == "terminal":
                terminal_source = TerminalSource(session_id, self.clock, ())
                self.sources.append((terminal_source, source_settings))
            elif source_type == "screen":
                screen_source = ScreenCaptureSource(session_id, self.clock, self.media_store)
                self.sources.append((screen_source, source_settings))
            else:
                self.health[f"source[{index}] {source_type}"] = ComponentHealth(
                    ComponentStatus.OFFLINE, "provider is not installed"
                )

    async def start(self) -> None:
        await self._publish_health("Event Bus", self.health["Event Bus"])
        for source, settings in self.sources:
            name = source.manifest.name
            try:
                await source.initialize(settings)
                await source.start(self.bus.publish)
                self.sessions.add_source(name)
                self.health[name] = await source.health()
            except Exception as exc:  # noqa: BLE001 - isolate provider failures
                self.health[name] = ComponentHealth(
                    ComponentStatus.OFFLINE, f"{type(exc).__name__}: {exc}"
                )
            await self._publish_health(name, self.health[name])

    async def refresh_health(self) -> dict[str, ComponentHealth]:
        for source, _ in self.sources:
            name = source.manifest.name
            previous = self.health.get(name)
            current = await source.health()
            self.health[name] = current
            if previous != current:
                await self._publish_health(name, current)
        return dict(self.health)

    async def _publish_health(self, name: str, health: ComponentHealth) -> None:
        manifest = self.sessions.current
        assert manifest is not None
        await self.bus.publish(
            EventEnvelope.new(
                timestamp=self.clock.now(),
                source="map.runtime",
                type="map.health.status",
                session_id=manifest.session_id,
                payload={
                    "component": name,
                    "status": health.status.value,
                    "message": health.message,
                    "details": dict(health.details),
                },
            )
        )

    async def stop(self) -> None:
        for source, _ in reversed(self.sources):
            try:
                await source.stop()
            finally:
                await source.dispose()
        self._subscription.close()
        self.event_store.close()
        if self.sessions.current is not None:
            self.sessions.end()

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.stop()


def example_camera_config(path: Path) -> None:
    path.write_text(
        'version = 1\nsession_root = "./sessions"\n\n[[sources]]\ntype = "camera"\ndevice_index = 0\ncapture_hz = 1.0\n',
        encoding="utf-8",
    )
