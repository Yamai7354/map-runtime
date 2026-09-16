"""Read-only serial and USB-device observation providers."""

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
    PluginManifest,
)
from map_runtime.ports import PublishEvent


@dataclass(slots=True)
class SerialSource:
    session_id: str
    clock: RuntimeClock
    port: str
    baudrate: int = 115200
    reconnect_seconds: float = 1.0
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.serial",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            capabilities=frozenset({Capability.OBSERVE_SERIAL}),
        )
    )
    _serial: Any = field(default=None, init=False, repr=False)
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _status: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    async def initialize(self, settings: dict[str, Any]) -> None:
        self.port = str(settings.get("port", self.port))
        self.baudrate = int(settings.get("baudrate", self.baudrate))
        self.reconnect_seconds = float(settings.get("reconnect_seconds", self.reconnect_seconds))

    def _open(self) -> None:
        try:
            import serial
        except ImportError as exc:
            raise RuntimeError("serial support requires the 'sensors' project extra") from exc
        self._serial = serial.Serial(self.port, self.baudrate, timeout=0.25, write_timeout=0)
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY, f"{self.port} at {self.baudrate} baud (read-only provider)"
        )

    async def start(self, publish: PublishEvent) -> None:
        try:
            self._open()
        except Exception as exc:  # noqa: BLE001 - provider starts offline and retries
            self._serial = None
            self._status = ComponentHealth(ComponentStatus.OFFLINE, f"{type(exc).__name__}: {exc}")

        async def run() -> None:
            import serial

            while True:
                try:
                    if self._serial is None:
                        try:
                            self._open()
                            await publish(
                                EventEnvelope.new(
                                    timestamp=self.clock.now(),
                                    source=self.manifest.name,
                                    type="map.serial.reconnected",
                                    session_id=self.session_id,
                                    payload={"port": self.port},
                                )
                            )
                        except (serial.SerialException, OSError):
                            await asyncio.sleep(self.reconnect_seconds)
                            continue
                    raw = await asyncio.to_thread(self._serial.readline)
                    if raw:
                        await publish(
                            EventEnvelope.new(
                                timestamp=self.clock.now(),
                                source=self.manifest.name,
                                type="map.serial.message",
                                session_id=self.session_id,
                                payload={
                                    "port": self.port,
                                    "text": raw.decode("utf-8", errors="replace").rstrip("\r\n"),
                                },
                            )
                        )
                except asyncio.CancelledError:
                    break
                except (serial.SerialException, OSError) as exc:
                    self._status = ComponentHealth(
                        ComponentStatus.OFFLINE, f"{type(exc).__name__}: {exc}"
                    )
                    await publish(
                        EventEnvelope.new(
                            timestamp=self.clock.now(),
                            source=self.manifest.name,
                            type="map.serial.disconnected",
                            session_id=self.session_id,
                            payload={"port": self.port, "error": type(exc).__name__},
                        )
                    )
                    if self._serial is not None:
                        self._serial.close()
                        self._serial = None
                    await asyncio.sleep(self.reconnect_seconds)

        self._task = asyncio.create_task(run(), name=f"serial-{self.port}")

    async def health(self) -> ComponentHealth:
        return self._status

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await self._task
            self._task = None
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        self._status = ComponentHealth(ComponentStatus.OFFLINE, "stopped")

    async def dispose(self) -> None:
        await self.stop()


@dataclass(frozen=True, slots=True)
class UsbDevice:
    device: str
    name: str
    hwid: str
    vid: int | None
    pid: int | None
    serial_number: str | None

    @property
    def identity(self) -> str:
        return self.serial_number or self.hwid or self.device

    def payload(self) -> dict[str, str | int | None]:
        return {
            "device": self.device,
            "name": self.name,
            "hwid": self.hwid,
            "vid": self.vid,
            "pid": self.pid,
            "serial_number": self.serial_number,
        }


@dataclass(slots=True)
class UsbDeviceSource:
    session_id: str
    clock: RuntimeClock
    vid: int | None = None
    pid: int | None = None
    poll_seconds: float = 0.25
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.usb.serial-devices",
            version="0.1.0",
            roles=frozenset({ComponentRole.SOURCE}),
            capabilities=frozenset({Capability.OBSERVE_USB}),
        )
    )
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _known: dict[str, UsbDevice] = field(default_factory=dict, init=False, repr=False)
    _status: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    async def initialize(self, settings: dict[str, Any]) -> None:
        if "vid" in settings:
            self.vid = int(str(settings["vid"]), 0)
        if "pid" in settings:
            self.pid = int(str(settings["pid"]), 0)
        self.poll_seconds = float(settings.get("poll_seconds", self.poll_seconds))
        self._known = {device.identity: device for device in self.scan()}
        self._status = ComponentHealth(
            ComponentStatus.HEALTHY,
            f"monitoring {len(self._known)} matching USB serial device(s)",
        )

    def scan(self) -> tuple[UsbDevice, ...]:
        try:
            from serial.tools import list_ports
        except ImportError as exc:
            raise RuntimeError(
                "USB serial monitoring requires the 'sensors' project extra"
            ) from exc
        devices = []
        for port in list_ports.comports():
            if self.vid is not None and port.vid != self.vid:
                continue
            if self.pid is not None and port.pid != self.pid:
                continue
            devices.append(
                UsbDevice(
                    port.device,
                    port.description,
                    port.hwid,
                    port.vid,
                    port.pid,
                    port.serial_number,
                )
            )
        return tuple(devices)

    async def start(self, publish: PublishEvent) -> None:
        for device in self._known.values():
            await publish(self._event("map.usb.connected", device))

        async def run() -> None:
            while True:
                try:
                    await asyncio.sleep(self.poll_seconds)
                    current = {device.identity: device for device in self.scan()}
                    for identity in self._known.keys() - current.keys():
                        await publish(self._event("map.usb.disconnected", self._known[identity]))
                    for identity in current.keys() - self._known.keys():
                        await publish(self._event("map.usb.connected", current[identity]))
                    for identity in current.keys() & self._known.keys():
                        if current[identity].device != self._known[identity].device:
                            await publish(self._event("map.usb.reenumerated", current[identity]))
                    self._known = current
                    self._status = ComponentHealth(
                        ComponentStatus.HEALTHY,
                        f"monitoring {len(self._known)} matching USB serial device(s)",
                    )
                except asyncio.CancelledError:
                    break
                except Exception as exc:  # noqa: BLE001 - source failure boundary
                    self._status = ComponentHealth(
                        ComponentStatus.DEGRADED, f"{type(exc).__name__}: {exc}; retrying"
                    )

        self._task = asyncio.create_task(run(), name="usb-device-monitor")

    def _event(self, event_type: str, device: UsbDevice) -> EventEnvelope:
        return EventEnvelope.new(
            timestamp=self.clock.now(),
            source=self.manifest.name,
            type=event_type,
            session_id=self.session_id,
            payload=device.payload(),
        )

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
