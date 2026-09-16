"""Optional local screen capture source, separate from terminal text capture."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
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
class ScreenCaptureSource:
    session_id: str
    clock: RuntimeClock
    media_store: FilesystemMediaStore
    monitor: int = 1
    capture_hz: float = 0.2
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.screen.mss",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            capabilities=frozenset({Capability.OBSERVE_SCREEN, Capability.WRITE_LOCAL_MEDIA}),
        )
    )
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _status: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    async def initialize(self, settings: dict[str, Any]) -> None:
        self.monitor = int(settings.get("monitor", self.monitor))
        self.capture_hz = float(settings.get("capture_hz", self.capture_hz))
        import mss

        with mss.mss() as capture:
            if self.monitor <= 0 or self.monitor >= len(capture.monitors):
                raise ValueError(f"monitor must be between 1 and {len(capture.monitors) - 1}")
            display = capture.monitors[self.monitor]
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY,
            f"monitor {self.monitor}: {display['width']}x{display['height']}",
        )

    async def capture_one(self) -> EventEnvelope:
        import mss
        import mss.tools

        start = self.clock.now()

        def grab() -> tuple[bytes, int, int]:
            with mss.mss() as capture:
                frame = capture.grab(capture.monitors[self.monitor])
                content = mss.tools.to_png(frame.rgb, frame.size)
                if content is None:
                    raise RuntimeError("PNG encoding failed")
                return content, frame.width, frame.height

        content, width, height = await asyncio.to_thread(grab)
        end = self.clock.now()
        interval = TimeRange(start, end)
        media = await self.media_store.put(content, media_type="image/png", time_range=interval)
        return EventEnvelope.new(
            timestamp=end,
            source=self.manifest.name,
            type="map.screen.frame",
            session_id=self.session_id,
            evidence=(EvidenceReference("media", media.uri, interval, media),),
            payload={"monitor": self.monitor, "width": width, "height": height},
        )

    async def start(self, publish: PublishEvent) -> None:
        async def run() -> None:
            while True:
                try:
                    await publish(await self.capture_one())
                    self._status = ComponentHealth(
                        ComponentStatus.HEALTHY, f"monitor {self.monitor} capturing"
                    )
                    await asyncio.sleep(1.0 / self.capture_hz)
                except asyncio.CancelledError:
                    break
                except Exception as exc:  # noqa: BLE001 - source failure boundary
                    self._status = ComponentHealth(
                        ComponentStatus.DEGRADED, f"{type(exc).__name__}: {exc}; retrying"
                    )
                    await asyncio.sleep(min(1.0, 1.0 / self.capture_hz))

        self._task = asyncio.create_task(run(), name=f"screen-{self.monitor}")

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
