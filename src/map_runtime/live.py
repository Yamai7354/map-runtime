"""Real-device runtime composition used by the live smoke command."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Self

from map_runtime.audio_perception import (
    AudioPerceptionPipeline,
    FasterWhisperTranscriptionProvider,
    SileroVoiceActivityDetector,
)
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
        self.audio_perception: AudioPerceptionPipeline | None = None
        self._audio_subscription: Any = None
        self.health: dict[str, ComponentHealth] = {
            "Event Bus": ComponentHealth(ComponentStatus.HEALTHY)
        }
        self._subscription = self.bus.subscribe("*", self.event_store.append)
        self._build_sources(manifest.session_id)
        self._build_audio_perception(manifest.session_id)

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

    def _build_audio_perception(self, session_id: str) -> None:
        settings = self.config.plugins.get("audio_input", {})
        if not bool(settings.get("enabled", False)):
            return
        configured_path = Path(
            str(settings.get("vad_model_path", "../models/speech/silero_vad.onnx"))
        ).expanduser()
        model_path = (
            configured_path
            if configured_path.is_absolute()
            else (self.config.config_dir / configured_path).resolve()
        )
        vad = SileroVoiceActivityDetector(
            model_path,
            threshold=float(settings.get("vad_threshold", 0.5)),
            min_speech_ms=int(settings.get("vad_min_speech_ms", 120)),
            min_silence_ms=int(settings.get("vad_min_silence_ms", 450)),
            max_speech_seconds=float(settings.get("max_speech_seconds", 12.0)),
        )
        transcription = FasterWhisperTranscriptionProvider(
            session_id,
            self.clock,
            self.media_store,
            model_name=str(settings.get("transcription_model", "large-v3-turbo")),
            device=str(settings.get("transcription_device", "cuda")),
            device_index=int(settings.get("transcription_device_index", 0)),
            compute_type=str(settings.get("transcription_compute_type", "float16")),
            language=(
                str(settings["transcription_language"])
                if settings.get("transcription_language")
                else None
            ),
            cuda_device_order=str(settings.get("cuda_device_order", "PCI_BUS_ID")),
            cuda_visible_devices=(
                str(settings["cuda_visible_devices"])
                if settings.get("cuda_visible_devices")
                else None
            ),
        )
        self.audio_perception = AudioPerceptionPipeline(
            session_id,
            self.clock,
            self.media_store,
            vad,
            transcription,
            pre_roll_chunks=int(settings.get("pre_roll_chunks", 2)),
        )

    async def start(self) -> None:
        await self._publish_health("Event Bus", self.health["Event Bus"])
        if self.audio_perception is not None:
            name = self.audio_perception.manifest.name
            settings = self.config.plugins.get("audio_input", {})
            try:
                await self.audio_perception.initialize(
                    warmup_transcription=bool(settings.get("warmup_transcription", True))
                )
                await self.audio_perception.start(self.bus.publish)
                self._audio_subscription = self.bus.subscribe(
                    "map.microphone.chunk", self.audio_perception.handle
                )
                self.health[name] = await self.audio_perception.health()
            except Exception as exc:  # noqa: BLE001 - isolate optional perception failure
                self.health[name] = ComponentHealth(
                    ComponentStatus.OFFLINE, f"{type(exc).__name__}: {exc}"
                )
            await self._publish_health(name, self.health[name])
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
        if self.audio_perception is not None:
            name = self.audio_perception.manifest.name
            previous = self.health.get(name)
            current = await self.audio_perception.health()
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
        if self._audio_subscription is not None:
            self._audio_subscription.close()
            self._audio_subscription = None
        if self.audio_perception is not None:
            await self.audio_perception.stop()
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
