"""Optional OpenCV camera source used by the Rocketfish reference path."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from time import perf_counter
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
class CameraInfo:
    index: int
    width: int
    height: int
    fps: float


@dataclass(slots=True)
class OpenCVCameraSource:
    session_id: str
    clock: RuntimeClock
    media_store: FilesystemMediaStore
    device_index: int = 0
    capture_hz: float = 1.0
    reconnect_seconds: float = 1.0
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.camera.opencv",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            capabilities=frozenset({Capability.OBSERVE_CAMERA, Capability.WRITE_LOCAL_MEDIA}),
        )
    )
    _capture: Any = field(default=None, init=False, repr=False)
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _status: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    async def initialize(self, settings: dict[str, Any]) -> None:
        self.device_index = int(settings.get("device_index", self.device_index))
        self.capture_hz = float(settings.get("capture_hz", self.capture_hz))
        self.reconnect_seconds = float(settings.get("reconnect_seconds", self.reconnect_seconds))
        if self.capture_hz <= 0:
            raise ValueError("capture_hz must be positive")
        if self.reconnect_seconds <= 0:
            raise ValueError("reconnect_seconds must be positive")

    def open(self) -> CameraInfo:
        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError("camera support requires the 'camera' project extra") from exc
        capture = cv2.VideoCapture(self.device_index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(self.device_index)
        if not capture.isOpened():
            self._status = ComponentHealth(
                ComponentStatus.OFFLINE, f"camera {self.device_index} unavailable"
            )
            raise RuntimeError(self._status.message)
        self._capture = capture
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if fps <= 0:
            started = perf_counter()
            measured = sum(bool(capture.read()[0]) for _ in range(6))
            elapsed = perf_counter() - started
            fps = measured / elapsed if measured and elapsed > 0 else 0.0
        info = CameraInfo(
            self.device_index,
            int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            fps,
        )
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY, f"{info.width}x{info.height} at {info.fps:.2f} FPS"
        )
        return info

    async def capture_one(self) -> EventEnvelope:
        if self._capture is None:
            self.open()
        import cv2

        start = self.clock.now()
        ok, frame = await asyncio.to_thread(self._capture.read)
        end = self.clock.now()
        if not ok or frame is None:
            self._status = ComponentHealth(ComponentStatus.DEGRADED, "frame capture failed")
            raise RuntimeError("frame capture failed")
        encoded_ok, encoded = cv2.imencode(".jpg", frame)
        if not encoded_ok:
            raise RuntimeError("JPEG encoding failed")
        media = await self.media_store.put(
            encoded.tobytes(), media_type="image/jpeg", time_range=TimeRange(start, end)
        )
        evidence = EvidenceReference("media", media.uri, TimeRange(start, end), media)
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY,
            f"camera {self.device_index} capturing",
        )
        return EventEnvelope.new(
            timestamp=end,
            source=self.manifest.name,
            type="map.camera.frame",
            session_id=self.session_id,
            evidence=(evidence,),
            payload={
                "width": int(frame.shape[1]),
                "height": int(frame.shape[0]),
                "device_index": self.device_index,
            },
        )

    async def start(self, publish: PublishEvent) -> None:
        self.open()

        async def run() -> None:
            while True:
                try:
                    await publish(await self.capture_one())
                    await asyncio.sleep(1.0 / self.capture_hz)
                except asyncio.CancelledError:
                    break
                except Exception as exc:  # noqa: BLE001 - source failure boundary
                    self._status = ComponentHealth(
                        ComponentStatus.DEGRADED, f"{type(exc).__name__}: {exc}; retrying"
                    )
                    self._release_capture()
                    await asyncio.sleep(self.reconnect_seconds)

        self._task = asyncio.create_task(run(), name=f"camera-{self.device_index}")

    async def health(self) -> ComponentHealth:
        return self._status

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await self._task
            self._task = None
        self._release_capture()
        self._status = ComponentHealth(ComponentStatus.OFFLINE, "stopped")

    async def dispose(self) -> None:
        await self.stop()

    def _release_capture(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
