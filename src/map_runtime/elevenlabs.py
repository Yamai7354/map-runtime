"""Optional ElevenLabs cloud providers for speech synthesis (TTS) and transcription (STT).

Both providers implement the same MAP ports as the local Chatterbox and faster-whisper
adapters, so they can be swapped in without changing the speech lifecycle.

The ``elevenlabs`` SDK reads ``ELEVENLABS_API_KEY`` from the environment. The key is never
passed through MAP configuration, logged, or written into events.
"""

from __future__ import annotations

import asyncio
import importlib
import io
import os
import wave
from collections.abc import Callable, Mapping, Sequence
from typing import Any
from uuid import uuid4

from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    Capability,
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    Confidence,
    EvidenceReference,
    JsonValue,
    MediaReference,
    Observation,
    PluginManifest,
    SpeechCapabilitySchema,
    SpeechParameterSpec,
    SpeechSynthesisRequest,
    SynthesisResult,
    TimeRange,
)
from map_runtime.ports import MediaStore

API_KEY_ENV = "ELEVENLABS_API_KEY"
TTS_PROVIDER_ID = "map.speech.elevenlabs"
STT_PROVIDER_ID = "map.transcription.elevenlabs"
DEFAULT_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # George, a pre-made voice usable on free plans
DEFAULT_TTS_MODEL = "eleven_v4"
DEFAULT_STT_MODEL = "scribe_v3"
PCM_SAMPLE_RATES = (16_000, 22_050, 24_000)
_VOICE_SETTING_NAMES = ("stability", "similarity_boost")


class ElevenLabsConfigurationError(RuntimeError):
    """Raised when the ElevenLabs SDK or API key is unavailable."""


def default_client_factory() -> Any:
    """Build an SDK client that reads the API key from the environment."""

    if not os.environ.get(API_KEY_ENV):
        raise ElevenLabsConfigurationError(f"{API_KEY_ENV} is not set in the environment")
    try:
        module = importlib.import_module("elevenlabs")
    except ModuleNotFoundError as exc:
        raise ElevenLabsConfigurationError(
            "install the optional extra: uv sync --extra elevenlabs"
        ) from exc
    return module.ElevenLabs()


def elevenlabs_tts_capabilities(model_id: str = DEFAULT_TTS_MODEL) -> SpeechCapabilitySchema:
    return SpeechCapabilitySchema(
        provider_id=TTS_PROVIDER_ID,
        provider_version="1.0.0",
        checkpoint_id=model_id,
        parameters=(
            SpeechParameterSpec(
                "stability", "float", 0.5, 0.0, 1.0,
                description="Lower is more expressive, higher is more consistent",
            ),
            SpeechParameterSpec(
                "similarity_boost", "float", 0.75, 0.0, 1.0,
                description="Higher stays closer to the reference voice",
            ),
            SpeechParameterSpec(
                "seed", "int", None, 0, 4_294_967_295,
                description="Best-effort determinism; the service does not guarantee it",
            ),
        ),
        supported_tags=("whispers", "laughs", "sighs", "sarcastic", "excited"),
        supported_formats=("wav",),
        max_text_length=5_000,
        seed_policy="best-effort server seed",
    )


class ElevenLabsSpeechProvider:
    """Cloud TTS that returns PCM-16 WAV so the existing sounddevice output can play it."""

    manifest = PluginManifest(
        name=TTS_PROVIDER_ID,
        version="1.0.0",
        roles=frozenset({ComponentRole.SPEECH_SYNTHESIS}),
        description="ElevenLabs cloud text-to-speech",
    )

    def __init__(
        self,
        media_store: MediaStore,
        *,
        voice_ids: Mapping[str, str] | None = None,
        default_voice_id: str = DEFAULT_VOICE_ID,
        model_id: str = DEFAULT_TTS_MODEL,
        sample_rate_hz: int = 24_000,
        timeout_seconds: float = 60.0,
        client_factory: Callable[[], Any] = default_client_factory,
        clock: RuntimeClock | None = None,
    ) -> None:
        if sample_rate_hz not in PCM_SAMPLE_RATES:
            raise ValueError(f"sample_rate_hz must be one of {PCM_SAMPLE_RATES}")
        self.media_store = media_store
        self.voice_ids = dict(voice_ids or {})
        self.default_voice_id = default_voice_id
        self.model_id = model_id
        self.sample_rate_hz = sample_rate_hz
        self.timeout_seconds = timeout_seconds
        self._client_factory = client_factory
        self._client: Any = None
        self._clock = clock or RuntimeClock()
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "provider not initialized")

    def capabilities(self) -> SpeechCapabilitySchema:
        return elevenlabs_tts_capabilities(self.model_id)

    async def health(self) -> ComponentHealth:
        return self._health

    def _resolve_voice_id(self, request: SpeechSynthesisRequest) -> str:
        if request.voice is None:
            return self.default_voice_id
        profile_id = request.voice.profile_id
        return self.voice_ids.get(profile_id, profile_id)

    def _resolve_parameters(self, request: SpeechSynthesisRequest) -> dict[str, JsonValue]:
        specs = {spec.name: spec for spec in self.capabilities().parameters}
        resolved: dict[str, JsonValue] = {}
        for name, value in request.provider_parameters.items():
            spec = specs.get(name)
            if spec is None:
                raise ValueError(f"unknown ElevenLabs parameter: {name}")
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise TypeError(f"ElevenLabs parameter {name} must be numeric")
            if spec.minimum is not None and value < spec.minimum:
                raise ValueError(f"ElevenLabs parameter {name} is below {spec.minimum}")
            if spec.maximum is not None and value > spec.maximum:
                raise ValueError(f"ElevenLabs parameter {name} is above {spec.maximum}")
            resolved[name] = value
        return resolved

    async def synthesize(self, request: SpeechSynthesisRequest) -> SynthesisResult:
        if len(request.text) > self.capabilities().max_text_length:
            raise ValueError("text exceeds the ElevenLabs provider limit")
        voice_id = self._resolve_voice_id(request)
        parameters = self._resolve_parameters(request)
        started = self._clock.now()
        self._health = ComponentHealth(ComponentStatus.BUSY, "synthesizing")
        try:
            pcm = await asyncio.wait_for(
                asyncio.to_thread(self._convert, request.text, voice_id, parameters),
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            self._health = ComponentHealth(
                ComponentStatus.DEGRADED, f"synthesis failed: {type(exc).__name__}"
            )
            raise
        ended = self._clock.now()
        audio = _pcm16_to_wav(pcm, self.sample_rate_hz)
        media = await self.media_store.put(
            audio, media_type="audio/wav", time_range=TimeRange(started, ended)
        )
        self._health = ComponentHealth(ComponentStatus.HEALTHY, "ready")
        seed = parameters.get("seed")
        return SynthesisResult(
            request_id=request.request_id,
            media=media,
            provider_id=TTS_PROVIDER_ID,
            provider_version=self.manifest.version,
            checkpoint_id=self.model_id,
            resolved_parameters={"voice_id": voice_id, **parameters},
            seed=seed if isinstance(seed, int) else None,
            duration_seconds=len(pcm) / 2 / self.sample_rate_hz,
            audio_format="wav",
            sample_rate_hz=self.sample_rate_hz,
            prompt_reference_hash=None,
            evidence_refs=request.evidence_refs,
        )

    def _convert(self, text: str, voice_id: str, parameters: Mapping[str, JsonValue]) -> bytes:
        if self._client is None:
            self._client = self._client_factory()
        kwargs: dict[str, Any] = {
            "voice_id": voice_id,
            "text": text,
            "model_id": self.model_id,
            "output_format": f"pcm_{self.sample_rate_hz}",
        }
        settings = {name: parameters[name] for name in _VOICE_SETTING_NAMES if name in parameters}
        if settings:
            voice_settings = importlib.import_module("elevenlabs").VoiceSettings
            kwargs["voice_settings"] = voice_settings(**settings)
        if "seed" in parameters:
            kwargs["seed"] = parameters["seed"]
        return b"".join(self._client.text_to_speech.convert(**kwargs))


class ElevenLabsTranscriptionProvider:
    """Cloud STT with Scribe, emitting the same ``speech.transcript`` observations as Whisper."""

    manifest = PluginManifest(
        name=STT_PROVIDER_ID,
        version="1.0.0",
        roles=frozenset({ComponentRole.PERCEPTION}),
        capabilities=frozenset({Capability.OBSERVE_MICROPHONE}),
        description="ElevenLabs Scribe cloud speech transcription",
    )

    def __init__(
        self,
        session_id: str,
        media_store: MediaStore,
        *,
        model_id: str = DEFAULT_STT_MODEL,
        language_code: str | None = "en",
        keyterms: Sequence[str] = (),
        diarize: bool = False,
        timeout_seconds: float = 120.0,
        client_factory: Callable[[], Any] = default_client_factory,
        clock: RuntimeClock | None = None,
    ) -> None:
        self.session_id = session_id
        self.media_store = media_store
        self.model_id = model_id
        self.language_code = language_code
        self.keyterms = tuple(keyterms)
        self.diarize = diarize
        self.timeout_seconds = timeout_seconds
        self._client_factory = client_factory
        self._client: Any = None
        self._clock = clock or RuntimeClock()
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "provider not initialized")

    async def health(self) -> ComponentHealth:
        return self._health

    async def transcribe(self, audio: MediaReference) -> Sequence[Observation]:
        content = await self.media_store.read(audio)
        self._health = ComponentHealth(ComponentStatus.BUSY, "transcribing")
        try:
            payload = await asyncio.wait_for(
                asyncio.to_thread(self._convert, content, audio.media_type),
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            self._health = ComponentHealth(
                ComponentStatus.DEGRADED, f"transcription failed: {type(exc).__name__}"
            )
            raise
        self._health = ComponentHealth(ComponentStatus.HEALTHY, "ready")
        probability = payload.get("language_probability")
        confidence = float(probability) if isinstance(probability, (int, float)) else 1.0
        return (
            Observation(
                id=f"obs_{uuid4().hex}",
                session_id=self.session_id,
                source=self.manifest.name,
                type="speech.transcript",
                timestamp=audio.time_range.end if audio.time_range else self._clock.now(),
                confidence=Confidence(min(max(confidence, 0.0), 1.0)),
                payload=payload,
                evidence=(EvidenceReference("media", audio.uri, audio.time_range, audio),),
            ),
        )

    def _convert(self, content: bytes, media_type: str) -> dict[str, JsonValue]:
        if self._client is None:
            self._client = self._client_factory()
        extension = media_type.rsplit("/", 1)[-1] or "wav"
        kwargs: dict[str, Any] = {
            "model_id": self.model_id,
            "file": (f"audio.{extension}", io.BytesIO(content), media_type),
        }
        if self.language_code:
            kwargs["language_code"] = self.language_code
        if self.keyterms:
            kwargs["keyterms"] = list(self.keyterms)
        if self.diarize:
            kwargs["diarize"] = True
        result = self._client.speech_to_text.convert(**kwargs)
        words: list[JsonValue] = [
            {
                "text": getattr(word, "text", ""),
                "start": getattr(word, "start", None),
                "end": getattr(word, "end", None),
                "type": getattr(word, "type", None),
                "speaker_id": getattr(word, "speaker_id", None),
            }
            for word in (getattr(result, "words", None) or ())
        ]
        return {
            "text": str(getattr(result, "text", "")).strip(),
            "language": getattr(result, "language_code", None),
            "language_probability": getattr(result, "language_probability", None),
            "model": self.model_id,
            "provider": "elevenlabs",
            "words": words,
        }


def _pcm16_to_wav(pcm: bytes, sample_rate_hz: int) -> bytes:
    if len(pcm) % 2:
        pcm = pcm[:-1]
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate_hz)
        wav.writeframes(pcm)
    return output.getvalue()
