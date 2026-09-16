"""Optional local WAV playback output for the ReSpeaker reference build."""

from __future__ import annotations

import asyncio
import importlib
import io
import wave
from typing import Any

from map_runtime.contracts import (
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    PluginManifest,
)


class SoundDeviceOutputProvider:
    manifest = PluginManifest(
        name="map.output.sounddevice",
        version="1.0.0",
        roles=frozenset({ComponentRole.OUTPUT}),
        capabilities=frozenset(),
        description="Local WAV playback through an explicitly selected audio device",
    )

    def __init__(self, *, device: int | str | None = None) -> None:
        self.device = device
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "not initialized")

    async def initialize(self, settings: dict[str, Any] | None = None) -> None:
        configured = (settings or {}).get("device")
        if configured is not None:
            self.device = configured
        sounddevice = importlib.import_module("sounddevice")
        await asyncio.to_thread(sounddevice.query_devices, self.device, "output")
        self._health = ComponentHealth(
            ComponentStatus.HEALTHY,
            "ready",
            {"device": str(self.device) if self.device is not None else "default"},
        )

    async def start(self, publish: Any = None) -> None:
        del publish

    async def health(self) -> ComponentHealth:
        return self._health

    async def emit(self, payload: bytes, *, media_type: str) -> None:
        if media_type != "audio/wav":
            raise ValueError("sounddevice output accepts audio/wav only")
        await asyncio.to_thread(self._play_wav, payload)

    async def stop(self) -> None:
        try:
            sounddevice = importlib.import_module("sounddevice")
            sounddevice.stop()
        except ModuleNotFoundError:
            pass

    async def dispose(self) -> None:
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "disposed")

    def _play_wav(self, payload: bytes) -> None:
        numpy = importlib.import_module("numpy")
        sounddevice = importlib.import_module("sounddevice")
        with wave.open(io.BytesIO(payload), "rb") as wav:
            if wav.getsampwidth() != 2:
                raise ValueError("reference playback currently requires PCM-16 WAV")
            channels = wav.getnchannels()
            sample_rate = wav.getframerate()
            frames = wav.readframes(wav.getnframes())
        audio = numpy.frombuffer(frames, dtype=numpy.int16)
        if channels > 1:
            audio = audio.reshape(-1, channels)
        sounddevice.play(audio, sample_rate, device=self.device, blocking=True)
