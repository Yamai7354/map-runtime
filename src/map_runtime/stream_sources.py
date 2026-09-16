"""Local microphone and read-only terminal/log stream providers."""

from __future__ import annotations

import asyncio
import io
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    Capability,
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    EventEnvelope,
    EvidenceReference,
    PluginManifest,
    TimeRange,
)
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.ports import PublishEvent


@dataclass(slots=True)
class MicrophoneSource:
    session_id: str
    clock: RuntimeClock
    media_store: FilesystemMediaStore
    device: int | str | None = None
    sample_rate: int = 16_000
    channels: int = 1
    chunk_seconds: float = 1.0
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.microphone.sounddevice",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            capabilities=frozenset({Capability.OBSERVE_MICROPHONE, Capability.WRITE_LOCAL_MEDIA}),
        )
    )
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _status: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    async def initialize(self, settings: dict[str, Any]) -> None:
        self.device = settings.get("device", self.device)
        self.sample_rate = int(settings.get("sample_rate", self.sample_rate))
        self.channels = int(settings.get("channels", self.channels))
        self.chunk_seconds = float(settings.get("chunk_seconds", self.chunk_seconds))
        try:
            import sounddevice as sd  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError("microphone support requires the 'sensors' project extra") from exc
        info = sd.query_devices(self.device, "input")
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY,
            f"{info['name']} at {self.sample_rate} Hz, {self.channels} channel(s)",
        )

    async def capture_one(self) -> EventEnvelope:
        import sounddevice as sd

        start = self.clock.now()
        frames = int(self.sample_rate * self.chunk_seconds)
        samples = await asyncio.to_thread(
            sd.rec,
            frames,
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="int16",
            device=self.device,
            blocking=True,
        )
        end = self.clock.now()
        output = io.BytesIO()
        with wave.open(output, "wb") as writer:
            writer.setnchannels(self.channels)
            writer.setsampwidth(2)
            writer.setframerate(self.sample_rate)
            writer.writeframes(samples.tobytes())
        interval = TimeRange(start, end)
        media = await self.media_store.put(
            output.getvalue(), media_type="audio/wav", time_range=interval
        )
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY,
            f"microphone {self.device!s} capturing at {self.sample_rate} Hz",
        )
        return EventEnvelope.new(
            timestamp=end,
            source=self.manifest.name,
            type="map.microphone.chunk",
            session_id=self.session_id,
            evidence=(EvidenceReference("media", media.uri, interval, media),),
            payload={
                "sample_rate": self.sample_rate,
                "channels": self.channels,
                "frames": frames,
            },
        )

    async def start(self, publish: PublishEvent) -> None:
        async def run() -> None:
            while True:
                try:
                    await publish(await self.capture_one())
                except asyncio.CancelledError:
                    break
                except Exception as exc:  # noqa: BLE001 - source failure boundary
                    self._status = ComponentHealth(
                        ComponentStatus.DEGRADED, f"{type(exc).__name__}: {exc}"
                    )
                    await asyncio.sleep(0.5)

        self._task = asyncio.create_task(run(), name="microphone-capture")

    async def health(self) -> ComponentHealth:
        return self._status

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await self._task
            self._task = None
        self._status = ComponentHealth(ComponentStatus.OFFLINE, "stopped")

    async def dispose(self) -> None:
        await self.stop()


@dataclass(slots=True)
class TerminalSource:
    session_id: str
    clock: RuntimeClock
    paths: tuple[Path, ...]
    poll_seconds: float = 0.2
    start_at_end: bool = True
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.terminal.tail",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            capabilities=frozenset({Capability.OBSERVE_TERMINAL}),
        )
    )
    _positions: dict[Path, int] = field(default_factory=dict, init=False, repr=False)
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _status: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    async def initialize(self, settings: dict[str, Any]) -> None:
        configured = settings.get("paths")
        if configured is not None:
            self.paths = tuple(Path(item).resolve() for item in configured)
        self.poll_seconds = float(settings.get("poll_seconds", self.poll_seconds))
        self.start_at_end = bool(settings.get("start_at_end", self.start_at_end))
        if not self.paths:
            raise ValueError("terminal source requires at least one text stream path")
        missing = [str(path) for path in self.paths if not path.is_file()]
        if missing:
            raise FileNotFoundError(f"terminal stream not found: {', '.join(missing)}")
        self._positions = {
            path: path.stat().st_size if self.start_at_end else 0 for path in self.paths
        }
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY, f"tailing {len(self.paths)} read-only text stream(s)"
        )

    async def start(self, publish: PublishEvent) -> None:
        async def run() -> None:
            while True:
                try:
                    await asyncio.sleep(self.poll_seconds)
                    for path in self.paths:
                        await self._read_new(path, publish)
                except asyncio.CancelledError:
                    break
                except OSError as exc:
                    self._status = ComponentHealth(
                        ComponentStatus.DEGRADED, f"{type(exc).__name__}: {exc}"
                    )

        self._task = asyncio.create_task(run(), name="terminal-tail")

    async def _read_new(self, path: Path, publish: PublishEvent) -> None:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            handle.seek(self._positions[path])
            for line in handle:
                await publish(
                    EventEnvelope.new(
                        timestamp=self.clock.now(),
                        source=f"{self.manifest.name}:{path.name}",
                        type="map.terminal.line",
                        session_id=self.session_id,
                        payload={"path": str(path), "text": line.rstrip("\r\n")},
                    )
                )
            self._positions[path] = handle.tell()

    async def health(self) -> ComponentHealth:
        return self._status

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await self._task
            self._task = None
        self._status = ComponentHealth(ComponentStatus.OFFLINE, "stopped")

    async def dispose(self) -> None:
        await self.stop()
