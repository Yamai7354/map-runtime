"""CPU voice activity detection and local speech transcription for MAP."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import io
import os
import sys
import tempfile
import wave
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    Capability,
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    Confidence,
    EventEnvelope,
    EvidenceReference,
    MediaReference,
    Observation,
    PluginManifest,
    TimeRange,
)
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.ports import PublishEvent, SpeechTranscriptionProvider


@dataclass(frozen=True, slots=True)
class VoiceActivityResult:
    active: bool
    started: bool
    ended: bool
    backend: str = "silero"


class StreamingVoiceActivityDetector(Protocol):
    def analyze_pcm16(self, content: bytes) -> VoiceActivityResult: ...

    def reset(self) -> None: ...

    def health(self) -> ComponentHealth: ...


class SileroVoiceActivityDetector:
    """Streaming Silero VAD through sherpa-onnx's CPU execution path."""

    def __init__(
        self,
        model_path: Path,
        *,
        sample_rate: int = 16_000,
        threshold: float = 0.5,
        min_speech_ms: int = 120,
        min_silence_ms: int = 450,
        max_speech_seconds: float = 12.0,
        detector_factory: Callable[[Any, float], Any] | None = None,
    ) -> None:
        if sample_rate != 16_000:
            raise ValueError("the MAP Silero reference provider requires 16 kHz audio")
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("Silero threshold must be between 0 and 1")
        if min_speech_ms < 0 or min_silence_ms < 0 or max_speech_seconds <= 0:
            raise ValueError("Silero duration settings must be non-negative")
        self.model_path = model_path.resolve()
        self.sample_rate = sample_rate
        self.threshold = threshold
        self.min_speech_ms = min_speech_ms
        self.min_silence_ms = min_silence_ms
        self.max_speech_seconds = max_speech_seconds
        self._detector_factory = detector_factory
        self._detector: Any = None
        self._numpy: Any = None
        self._pending: Any = None
        self._window_size = 512
        self._last_active = False
        self._dll_directory: Any = None
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "not initialized")

    def initialize(self) -> None:
        if not self.model_path.is_file():
            raise FileNotFoundError(f"Silero VAD model not found: {self.model_path}")
        if importlib.util.find_spec("numpy") is None:
            raise RuntimeError("Silero VAD requires the 'speech-input' project extra")
        numpy = importlib.import_module("numpy")
        self._numpy = numpy
        self._pending = numpy.empty(0, dtype=numpy.float32)

        if self._detector_factory is not None:
            self._detector = self._detector_factory(self, self.max_speech_seconds * 2)
        else:
            if importlib.util.find_spec("sherpa_onnx") is None:
                raise RuntimeError("Silero VAD requires the 'speech-input' project extra")
            if sys.platform == "win32":
                ort_dlls = Path(sys.prefix) / "Lib" / "site-packages" / "onnxruntime" / "capi"
                if ort_dlls.exists():
                    self._dll_directory = os.add_dll_directory(str(ort_dlls))
            importlib.import_module("onnxruntime")
            sherpa_onnx = importlib.import_module("sherpa_onnx")
            config = sherpa_onnx.VadModelConfig()
            config.silero_vad.model = str(self.model_path)
            config.silero_vad.threshold = self.threshold
            config.silero_vad.min_speech_duration = self.min_speech_ms / 1000.0
            config.silero_vad.min_silence_duration = self.min_silence_ms / 1000.0
            config.silero_vad.max_speech_duration = self.max_speech_seconds
            config.sample_rate = self.sample_rate
            self._window_size = int(config.silero_vad.window_size)
            self._detector = sherpa_onnx.VoiceActivityDetector(
                config,
                buffer_size_in_seconds=max(30.0, self.max_speech_seconds * 2),
            )
        self._health = ComponentHealth(
            ComponentStatus.HEALTHY,
            "Silero VAD ready on CPU",
            {
                "backend": "silero",
                "device": "cpu",
                "sample_rate_hz": self.sample_rate,
                "threshold": self.threshold,
                "model": self.model_path.name,
            },
        )

    def analyze_pcm16(self, content: bytes) -> VoiceActivityResult:
        if self._detector is None or self._numpy is None:
            raise RuntimeError("Silero VAD is not initialized")
        if len(content) % 2:
            raise ValueError("PCM16 content must contain complete samples")
        normalized = self._numpy.frombuffer(content, dtype="<i2").astype(
            self._numpy.float32
        ) / 32768.0
        self._pending = self._numpy.concatenate((self._pending, normalized))
        while len(self._pending) >= self._window_size:
            self._detector.accept_waveform(self._pending[: self._window_size])
            self._pending = self._pending[self._window_size :]
        active = bool(self._detector.is_speech_detected())
        result = VoiceActivityResult(
            active=active,
            started=active and not self._last_active,
            ended=self._last_active and not active,
        )
        self._last_active = active
        return result

    def reset(self) -> None:
        if self._detector is not None:
            self._detector.reset()
        if self._numpy is not None:
            self._pending = self._numpy.empty(0, dtype=self._numpy.float32)
        self._last_active = False

    def health(self) -> ComponentHealth:
        return self._health


class FasterWhisperTranscriptionProvider:
    """Local faster-whisper provider with the Voice Lab CUDA-to-CPU recovery path."""

    manifest = PluginManifest(
        name="map.transcription.faster-whisper",
        version="1.0.0",
        roles=frozenset({ComponentRole.PERCEPTION}),
        capabilities=frozenset({Capability.OBSERVE_MICROPHONE}),
        description="Local faster-whisper speech transcription",
    )

    def __init__(
        self,
        session_id: str,
        clock: RuntimeClock,
        media_store: FilesystemMediaStore,
        *,
        model_name: str = "large-v3-turbo",
        device: str = "cuda",
        device_index: int = 0,
        compute_type: str = "float16",
        language: str | None = "en",
        cuda_device_order: str = "PCI_BUS_ID",
        cuda_visible_devices: str | None = None,
        model_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.session_id = session_id
        self.clock = clock
        self.media_store = media_store
        self.model_name = model_name
        self.active_device = device
        self.device_index = device_index
        self.active_compute_type = compute_type
        self.language = language
        self.cuda_device_order = cuda_device_order
        self.cuda_visible_devices = cuda_visible_devices
        self._model_factory = model_factory
        self._model: Any = None
        self._cuda_dll_directory: Any = None
        self._lock = asyncio.Lock()
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "not initialized")
        self.fallback_reason: str | None = None

    async def initialize(self, *, warmup: bool = False) -> None:
        if self._model_factory is None and importlib.util.find_spec("faster_whisper") is None:
            raise RuntimeError("faster-whisper requires the 'speech-input' project extra")
        self._health = ComponentHealth(
            ComponentStatus.HEALTHY,
            "configured; model loads on first transcription",
            self._details(),
        )
        if warmup:
            await asyncio.to_thread(self._load_model)

    async def transcribe(self, audio: MediaReference) -> Sequence[Observation]:
        async with self._lock:
            self._health = ComponentHealth(ComponentStatus.BUSY, "transcribing", self._details())
            try:
                content = await self.media_store.read(audio)
                result = await asyncio.to_thread(self._transcribe_sync, content)
                confidence = self._confidence(result)
                timestamp = audio.time_range.end if audio.time_range else self.clock.now()
                evidence = (EvidenceReference("media", audio.uri, audio.time_range, audio),)
                observation = Observation(
                    id=f"obs_{uuid4().hex}",
                    session_id=self.session_id,
                    source=self.manifest.name,
                    type="speech.transcript",
                    timestamp=timestamp,
                    confidence=Confidence(confidence),
                    payload=result,
                    evidence=evidence,
                )
                self._health = ComponentHealth(
                    ComponentStatus.HEALTHY,
                    "ready",
                    self._details(),
                )
                return (observation,)
            except Exception as exc:
                self._health = ComponentHealth(
                    ComponentStatus.DEGRADED,
                    f"{type(exc).__name__}: {exc}",
                    self._details(),
                )
                raise

    async def health(self) -> ComponentHealth:
        return self._health

    def _load_model(self) -> None:
        if self._model is not None:
            return
        if self.active_device == "cuda":
            os.environ["CUDA_DEVICE_ORDER"] = self.cuda_device_order
            if self.cuda_visible_devices:
                os.environ["CUDA_VISIBLE_DEVICES"] = self.cuda_visible_devices
            if sys.platform == "win32":
                torch_lib = Path(sys.prefix) / "Lib" / "site-packages" / "torch" / "lib"
                cublas = torch_lib / "cublas64_12.dll"
                if cublas.is_file():
                    self._cuda_dll_directory = os.add_dll_directory(str(torch_lib))
                    path_entries = os.environ.get("PATH", "").split(os.pathsep)
                    if str(torch_lib) not in path_entries:
                        os.environ["PATH"] = f"{torch_lib}{os.pathsep}{os.environ.get('PATH', '')}"
        factory = self._model_factory
        if factory is None:
            factory = importlib.import_module("faster_whisper").WhisperModel
        self._model = factory(
            self.model_name,
            device=self.active_device,
            device_index=self.device_index if self.active_device == "cuda" else 0,
            compute_type=self.active_compute_type,
        )
        self._health = ComponentHealth(ComponentStatus.HEALTHY, "model loaded", self._details())

    def _transcribe_sync(self, content: bytes) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="map-whisper-") as temporary:
            audio_path = Path(temporary) / "utterance.wav"
            audio_path.write_bytes(content)
            try:
                return self._transcribe_once(audio_path)
            except Exception as exc:
                if self.active_device != "cuda" or not self._is_cuda_runtime_error(exc):
                    raise
                self._model = None
                self.active_device = "cpu"
                self.active_compute_type = "int8"
                self.fallback_reason = str(exc)
                return self._transcribe_once(audio_path)

    def _transcribe_once(self, path: Path) -> dict[str, Any]:
        self._load_model()
        segments, info = self._model.transcribe(
            str(path),
            beam_size=5,
            vad_filter=True,
            language=self.language,
            condition_on_previous_text=False,
        )
        materialized = list(segments)
        no_speech = [float(item.no_speech_prob) for item in materialized]
        log_probs = [float(item.avg_logprob) for item in materialized]
        return {
            "text": " ".join(item.text.strip() for item in materialized).strip(),
            "language": str(info.language),
            "language_probability": round(float(info.language_probability), 4),
            "no_speech_probability": (
                round(sum(no_speech) / len(no_speech), 4) if no_speech else None
            ),
            "avg_log_probability": (
                round(sum(log_probs) / len(log_probs), 4) if log_probs else None
            ),
            "segments": [
                {
                    "start": round(float(item.start), 2),
                    "end": round(float(item.end), 2),
                    "text": item.text.strip(),
                }
                for item in materialized
            ],
            "model": self.model_name,
            "device": self.active_device,
            "compute_type": self.active_compute_type,
        }

    def _details(self) -> dict[str, Any]:
        return {
            "model": self.model_name,
            "device": self.active_device,
            "device_index": self.device_index,
            "compute_type": self.active_compute_type,
            "loaded": self._model is not None,
            "fallback_reason": self.fallback_reason,
        }

    @staticmethod
    def _confidence(result: dict[str, Any]) -> float:
        language_probability = float(result.get("language_probability") or 0.0)
        no_speech = result.get("no_speech_probability")
        speech_probability = 1.0 if no_speech is None else 1.0 - float(no_speech)
        return max(0.0, min(1.0, (language_probability + speech_probability) / 2.0))

    @staticmethod
    def _is_cuda_runtime_error(exc: Exception) -> bool:
        message = str(exc).lower()
        return any(marker in message for marker in ("cublas", "cudnn", "cuda", "cufft", "curand"))


@dataclass(slots=True)
class _AudioChunk:
    pcm: bytes
    event: EventEnvelope


@dataclass(slots=True)
class AudioPerceptionPipeline:
    """Turns microphone chunks into shared speech state and transcript events."""

    session_id: str
    clock: RuntimeClock
    media_store: FilesystemMediaStore
    vad: StreamingVoiceActivityDetector
    transcription: SpeechTranscriptionProvider
    pre_roll_chunks: int = 2
    manifest: PluginManifest = field(
        default_factory=lambda: PluginManifest(
            name="map.perception.audio",
            version="1.0.0",
            roles=frozenset({ComponentRole.PERCEPTION}),
            capabilities=frozenset({Capability.OBSERVE_MICROPHONE, Capability.WRITE_LOCAL_MEDIA}),
            description="Shared VAD and transcription event pipeline",
        )
    )
    _publish: PublishEvent | None = field(default=None, init=False, repr=False)
    _speaking: bool = field(default=False, init=False, repr=False)
    _pre_roll: deque[_AudioChunk] = field(init=False, repr=False)
    _utterance: list[_AudioChunk] = field(default_factory=list, init=False, repr=False)
    _tasks: set[asyncio.Task[None]] = field(default_factory=set, init=False, repr=False)
    _health: ComponentHealth = field(
        default_factory=lambda: ComponentHealth(ComponentStatus.OFFLINE, "not initialized"),
        init=False,
    )

    def __post_init__(self) -> None:
        if self.pre_roll_chunks < 0:
            raise ValueError("pre_roll_chunks cannot be negative")
        self._pre_roll = deque(maxlen=self.pre_roll_chunks)

    async def initialize(self, *, warmup_transcription: bool = False) -> None:
        initializer = getattr(self.vad, "initialize", None)
        if initializer is not None:
            await asyncio.to_thread(initializer)
        transcription_initializer = getattr(self.transcription, "initialize", None)
        if transcription_initializer is not None:
            await transcription_initializer(warmup=warmup_transcription)
        self._health = ComponentHealth(
            ComponentStatus.HEALTHY,
            "listening for microphone chunks",
            {"vad": "silero", "transcription": self.transcription.manifest.name},
        )

    async def start(self, publish: PublishEvent) -> None:
        self._publish = publish

    async def handle(self, event: EventEnvelope) -> None:
        if event.event_type != "map.microphone.chunk" or self._publish is None:
            return
        media = next(
            (reference.media for reference in event.evidence_refs if reference.media is not None),
            None,
        )
        if media is None:
            return
        content = await self.media_store.read(media)
        pcm, sample_rate, channels = self._read_pcm16_wav(content)
        if sample_rate != 16_000 or channels != 1:
            raise ValueError("Silero input must be 16 kHz mono PCM16 WAV")
        decision = await asyncio.to_thread(self.vad.analyze_pcm16, pcm)
        chunk = _AudioChunk(pcm, event)

        if decision.started:
            self._speaking = True
            self._utterance = [*self._pre_roll, chunk]
            self._pre_roll.clear()
            await self._publish_state("started", event, decision)
        elif self._speaking:
            self._utterance.append(chunk)

        if decision.ended and self._speaking:
            self._speaking = False
            utterance = tuple(self._utterance)
            self._utterance.clear()
            reference = await self._store_utterance(utterance, sample_rate)
            await self._publish_state("ended", event, decision, reference)
            task = asyncio.create_task(
                self._transcribe(reference, event),
                name=f"speech-transcription-{event.event_id}",
            )
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        elif not self._speaking:
            self._pre_roll.append(chunk)

    async def health(self) -> ComponentHealth:
        if self._health.status == ComponentStatus.DEGRADED:
            return self._health
        vad_health = self.vad.health()
        transcription_health = await self.transcription.health()
        statuses = {vad_health.status, transcription_health.status}
        status = ComponentStatus.BUSY if ComponentStatus.BUSY in statuses else ComponentStatus.HEALTHY
        return ComponentHealth(
            status,
            "speech active" if self._speaking else "listening",
            {
                "speaking": self._speaking,
                "vad_status": vad_health.status.value,
                "transcription_status": transcription_health.status.value,
            },
        )

    async def stop(self) -> None:
        if self._tasks:
            await asyncio.gather(*tuple(self._tasks), return_exceptions=True)
        self.vad.reset()
        self._publish = None
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "stopped")

    async def _publish_state(
        self,
        state: str,
        event: EventEnvelope,
        decision: VoiceActivityResult,
        media: MediaReference | None = None,
    ) -> None:
        assert self._publish is not None
        evidence = event.evidence_refs
        if media is not None:
            evidence = (EvidenceReference("media", media.uri, media.time_range, media),)
        await self._publish(
            EventEnvelope.new(
                timestamp=event.timestamp,
                source=self.manifest.name,
                type=f"map.speech.{state}",
                session_id=self.session_id,
                confidence=0.95,
                payload={
                    "speaking": state == "started",
                    "state": state,
                    "vad_backend": decision.backend,
                },
                evidence=evidence,
                causation_id=event.event_id,
            )
        )

    async def _store_utterance(
        self, chunks: Sequence[_AudioChunk], sample_rate: int
    ) -> MediaReference:
        if not chunks:
            raise RuntimeError("cannot store an empty utterance")
        output = io.BytesIO()
        with wave.open(output, "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(sample_rate)
            writer.writeframes(b"".join(chunk.pcm for chunk in chunks))
        first_range = self._event_range(chunks[0].event)
        last_range = self._event_range(chunks[-1].event)
        interval = TimeRange(first_range.start, last_range.end)
        return await self.media_store.put(
            output.getvalue(),
            media_type="audio/wav",
            time_range=interval,
        )

    async def _transcribe(self, media: MediaReference, cause: EventEnvelope) -> None:
        assert self._publish is not None
        try:
            observations = await self.transcription.transcribe(media)
            for observation in observations:
                await self._publish(
                    EventEnvelope.new(
                        timestamp=observation.timestamp,
                        source=observation.source,
                        type="map.speech.transcript",
                        session_id=observation.session_id,
                        confidence=observation.confidence.value,
                        payload=dict(observation.payload),
                        evidence=observation.evidence,
                        causation_id=cause.event_id,
                        metadata={"observation_id": observation.id},
                    )
                )
        except Exception as exc:  # noqa: BLE001 - provider failure boundary
            self._health = ComponentHealth(
                ComponentStatus.DEGRADED,
                f"transcription failed: {type(exc).__name__}: {exc}",
            )
            await self._publish(
                EventEnvelope.new(
                    timestamp=self.clock.now(),
                    source=self.manifest.name,
                    type="map.speech.transcription_failed",
                    session_id=self.session_id,
                    confidence=1.0,
                    payload={"error_type": type(exc).__name__, "message": str(exc)},
                    evidence=(EvidenceReference("media", media.uri, media.time_range, media),),
                    causation_id=cause.event_id,
                )
            )

    @staticmethod
    def _read_pcm16_wav(content: bytes) -> tuple[bytes, int, int]:
        with wave.open(io.BytesIO(content), "rb") as reader:
            if reader.getsampwidth() != 2:
                raise ValueError("audio chunks must use PCM16 samples")
            return reader.readframes(reader.getnframes()), reader.getframerate(), reader.getnchannels()

    @staticmethod
    def _event_range(event: EventEnvelope) -> TimeRange:
        reference = next(
            (item for item in event.evidence_refs if item.time_range is not None),
            None,
        )
        return reference.time_range if reference and reference.time_range else TimeRange(
            event.timestamp, event.timestamp
        )
