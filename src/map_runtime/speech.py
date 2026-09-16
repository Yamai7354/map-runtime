"""Optional local speech providers and the Chatterbox Turbo reference adapter."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import io
import os
import random
import re
import wave
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    JsonValue,
    PluginManifest,
    ResolvedSpeechRequest,
    SpeechCapabilitySchema,
    SpeechParameterSpec,
    SpeechSynthesisRequest,
    SynthesisResult,
    TimeRange,
    VoiceIdentityBundle,
)
from map_runtime.ports import MediaStore, PublishEvent

PROVIDER_ID = "map.speech.chatterbox-turbo"
CHECKPOINT_ID = "ResembleAI/chatterbox-turbo"
SUPPORTED_TAGS = ("cough", "laugh", "chuckle", "sigh")
_TAG_PATTERN = re.compile(r"\[([^\[\]]+)\]")


class SpeechValidationError(ValueError):
    """A request cannot be rendered without silently changing its meaning."""


@dataclass(frozen=True, slots=True)
class ChatterboxVoiceProfile:
    profile_id: str
    reference_audio: Path | None
    seed: int
    sampling_settings: Mapping[str, JsonValue] = field(
        default_factory=lambda: {
            "temperature": 0.8,
            "top_p": 0.95,
            "top_k": 1_000,
            "repetition_penalty": 1.2,
            "norm_loudness": True,
        }
    )

    def __post_init__(self) -> None:
        if not self.profile_id:
            raise ValueError("profile_id is required")
        if self.seed == 0:
            raise ValueError("voice identity seed must be nonzero; zero means random")
        object.__setattr__(self, "sampling_settings", dict(self.sampling_settings))


def chatterbox_turbo_capabilities(version: str = "0.1.7") -> SpeechCapabilitySchema:
    return SpeechCapabilitySchema(
        provider_id=PROVIDER_ID,
        provider_version=version,
        checkpoint_id=CHECKPOINT_ID,
        parameters=(
            SpeechParameterSpec("temperature", "float", 0.8, 0.05, 2.0),
            SpeechParameterSpec("top_p", "float", 0.95, 0.0, 1.0),
            SpeechParameterSpec("top_k", "integer", 1_000, 1, 2_000),
            SpeechParameterSpec("repetition_penalty", "float", 1.2, 1.0, 2.0),
            SpeechParameterSpec("norm_loudness", "boolean", True),
            SpeechParameterSpec(
                "seed_num",
                "integer",
                0,
                dynamic_override=False,
                description="Adapter-level RNG seed; fixed by the opaque voice profile.",
            ),
        ),
        supported_tags=SUPPORTED_TAGS,
        supported_formats=("wav",),
        supported_intent_dimensions=(),
        max_text_length=2_000,
        seed_policy="nonzero profile seed is applied to Python, NumPy, and PyTorch RNGs",
        unsupported_parameters={
            "exaggeration": "accepted but ignored by Chatterbox Turbo 0.1.7",
            "cfg_weight": "accepted but ignored by Chatterbox Turbo 0.1.7",
            "min_p": "accepted but ignored by Chatterbox Turbo 0.1.7",
        },
    )


class ChatterboxTurboProvider:
    """Direct, optional adapter for the official locally installed Turbo package."""

    manifest = PluginManifest(
        name=PROVIDER_ID,
        version="1.0.0",
        roles=frozenset({ComponentRole.SPEECH_SYNTHESIS}),
        description="Local ResembleAI Chatterbox Turbo speech synthesis",
    )

    def __init__(
        self,
        media_store: MediaStore,
        profiles: Mapping[str, ChatterboxVoiceProfile],
        *,
        default_profile_id: str,
        device: str = "cuda",
        cuda_device_order: str = "PCI_BUS_ID",
        cuda_visible_devices: str | None = None,
        timeout_seconds: float = 120.0,
        model_factory: Callable[[str], Any] | None = None,
        clock: RuntimeClock | None = None,
    ) -> None:
        if default_profile_id not in profiles:
            raise ValueError("default voice profile is not configured")
        self.media_store = media_store
        self.profiles = dict(profiles)
        self.default_profile_id = default_profile_id
        self.device = device
        self.cuda_device_order = cuda_device_order
        self.cuda_visible_devices = cuda_visible_devices
        self.timeout_seconds = timeout_seconds
        self._model_factory = model_factory
        self._clock = clock or RuntimeClock()
        self._model: Any = None
        self._lock = asyncio.Lock()
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "provider not initialized")
        self._version = "0.1.7"

    def capabilities(self) -> SpeechCapabilitySchema:
        return chatterbox_turbo_capabilities(self._version)

    async def initialize(self, settings: dict[str, Any] | None = None) -> None:
        del settings
        self._health = ComponentHealth(ComponentStatus.BUSY, "loading Chatterbox Turbo")
        try:
            await asyncio.to_thread(self._load_model)
        except Exception as exc:
            self._health = ComponentHealth(
                ComponentStatus.OFFLINE,
                f"model load failed: {type(exc).__name__}: {exc}",
            )
            raise
        details: dict[str, JsonValue] = {
            "device": self.device,
            "checkpoint": CHECKPOINT_ID,
            "version": self._version,
        }
        if self.device.startswith("cuda"):
            torch = importlib.import_module("torch")
            if torch.cuda.is_available():
                details["cuda_device_name"] = str(torch.cuda.get_device_name(torch.cuda.current_device()))
                details["cuda_visible_devices"] = os.environ.get("CUDA_VISIBLE_DEVICES")
        self._health = ComponentHealth(
            ComponentStatus.HEALTHY,
            "ready",
            details,
        )

    async def start(self, publish: PublishEvent | None = None) -> None:
        del publish

    async def health(self) -> ComponentHealth:
        return self._health

    async def stop(self) -> None:
        if self._health.status == ComponentStatus.BUSY:
            self._health = ComponentHealth(ComponentStatus.DEGRADED, "stopping after active synthesis")

    async def dispose(self) -> None:
        self._model = None
        try:
            torch = importlib.import_module("torch")
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ModuleNotFoundError:
            pass
        self._health = ComponentHealth(ComponentStatus.OFFLINE, "disposed")

    def resolve(self, request: SpeechSynthesisRequest) -> ResolvedSpeechRequest:
        capability = self.capabilities()
        if len(request.text) > capability.max_text_length:
            raise SpeechValidationError(
                f"text exceeds provider limit of {capability.max_text_length} characters"
            )
        profile_id = request.voice.profile_id if request.voice else self.default_profile_id
        try:
            profile = self.profiles[profile_id]
        except KeyError as exc:
            raise SpeechValidationError(f"unknown voice profile: {profile_id}") from exc

        for name in request.provider_parameters:
            if name in capability.unsupported_parameters:
                reason = capability.unsupported_parameters[name]
                raise SpeechValidationError(f"unsupported Turbo parameter {name}: {reason}")
        specifications = {item.name: item for item in capability.parameters}
        resolved = dict(profile.sampling_settings)
        for name, value in request.provider_parameters.items():
            specification = specifications.get(name)
            if specification is None:
                raise SpeechValidationError(f"unknown Turbo parameter: {name}")
            if not specification.dynamic_override:
                raise SpeechValidationError(f"parameter is profile-controlled: {name}")
            self._validate_parameter(specification, value)
            resolved[name] = value
        for specification in capability.parameters:
            if specification.name == "seed_num":
                continue
            value = resolved.get(specification.name, specification.default)
            self._validate_parameter(specification, value)
            resolved[specification.name] = value

        tags = tuple(match.group(1).strip().lower() for match in _TAG_PATTERN.finditer(request.text))
        unsupported_tags = tuple(tag for tag in tags if tag not in capability.supported_tags)
        if unsupported_tags:
            raise SpeechValidationError(
                "unsupported paralinguistic tags: " + ", ".join(sorted(set(unsupported_tags)))
            )
        warnings = tuple(
            f"intent dimension '{name}' has no verified Turbo mapping; prepared text is unchanged"
            for name in (request.intent.active_dimensions() if request.intent else ())
        )
        prompt_hash = self._prompt_hash(profile.reference_audio)
        identity = VoiceIdentityBundle(
            provider_id=PROVIDER_ID,
            voice_profile_id=profile.profile_id,
            seed=profile.seed,
            sampling_settings=resolved,
            provider_options={"reference_kind": "file" if profile.reference_audio else "builtin"},
        )
        return ResolvedSpeechRequest(
            request_id=request.request_id,
            text=request.text,
            provider_id=PROVIDER_ID,
            voice_identity=identity,
            provider_parameters=resolved,
            prompt_reference_hash=prompt_hash,
            warnings=warnings,
            evidence_refs=request.evidence_refs,
        )

    async def synthesize(self, request: SpeechSynthesisRequest) -> SynthesisResult:
        resolved = self.resolve(request)
        if self._model is None:
            await self.initialize()
        async with self._lock:
            self._health = ComponentHealth(ComponentStatus.BUSY, "synthesizing")
            started = self._clock.now()
            try:
                audio, duration, sample_rate = await asyncio.wait_for(
                    asyncio.to_thread(self._render_wav, resolved),
                    timeout=self.timeout_seconds,
                )
            except TimeoutError:
                self._health = ComponentHealth(ComponentStatus.DEGRADED, "synthesis timed out")
                raise
            except asyncio.CancelledError:
                self._health = ComponentHealth(ComponentStatus.DEGRADED, "synthesis cancelled")
                raise
            except Exception as exc:
                self._health = ComponentHealth(
                    ComponentStatus.DEGRADED,
                    f"synthesis failed: {type(exc).__name__}: {exc}",
                )
                raise
            ended = self._clock.now()
            media = await self.media_store.put(
                audio,
                media_type="audio/wav",
                time_range=TimeRange(started, ended),
            )
            self._health = ComponentHealth(ComponentStatus.HEALTHY, "ready")
        return SynthesisResult(
            request_id=resolved.request_id,
            media=media,
            provider_id=PROVIDER_ID,
            provider_version=self._version,
            checkpoint_id=CHECKPOINT_ID,
            resolved_parameters=resolved.provider_parameters,
            seed=resolved.voice_identity.seed,
            duration_seconds=duration,
            audio_format="wav",
            sample_rate_hz=sample_rate,
            prompt_reference_hash=resolved.prompt_reference_hash,
            warnings=resolved.warnings,
            evidence_refs=resolved.evidence_refs,
        )

    def _load_model(self) -> None:
        if self._model is not None:
            return
        if self.device.startswith("cuda"):
            os.environ["CUDA_DEVICE_ORDER"] = self.cuda_device_order
            if self.cuda_visible_devices:
                os.environ["CUDA_VISIBLE_DEVICES"] = self.cuda_visible_devices
        if self._model_factory is not None:
            self._model = self._model_factory(self.device)
            return
        chatterbox = importlib.import_module("chatterbox")
        model_module = importlib.import_module("chatterbox.tts_turbo")
        self._version = str(chatterbox.__version__)
        self._model = model_module.ChatterboxTurboTTS.from_pretrained(self.device)

    def _render_wav(self, resolved: ResolvedSpeechRequest) -> tuple[bytes, float, int]:
        profile = self.profiles[resolved.voice_identity.voice_profile_id]
        self._set_seed(resolved.voice_identity.seed)
        parameters = resolved.provider_parameters
        waveform = self._model.generate(
            resolved.text,
            audio_prompt_path=str(profile.reference_audio) if profile.reference_audio else None,
            temperature=float(cast(int | float, parameters["temperature"])),
            top_p=float(cast(int | float, parameters["top_p"])),
            top_k=int(cast(int, parameters["top_k"])),
            repetition_penalty=float(cast(int | float, parameters["repetition_penalty"])),
            norm_loudness=bool(parameters["norm_loudness"]),
        )
        numpy = importlib.import_module("numpy")
        soundfile = importlib.import_module("soundfile")
        audio = waveform.squeeze().detach().cpu().numpy().astype(numpy.float32, copy=False)
        if not audio.size:
            raise RuntimeError("Chatterbox Turbo returned no audio")
        sample_rate = int(self._model.sr)
        output = io.BytesIO()
        soundfile.write(output, audio, sample_rate, format="WAV", subtype="PCM_16")
        return output.getvalue(), len(audio) / sample_rate, sample_rate

    @staticmethod
    def _set_seed(seed: int | None) -> None:
        if seed is None or seed == 0:
            return
        numpy = importlib.import_module("numpy")
        torch = importlib.import_module("torch")
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed(seed)
            torch.cuda.manual_seed_all(seed)
        random.seed(seed)
        numpy.random.seed(seed)

    @staticmethod
    def _prompt_hash(path: Path | None) -> str | None:
        if path is None:
            return None
        resolved = path.resolve()
        if not resolved.is_file():
            raise SpeechValidationError(f"voice reference was not found: {resolved}")
        return hashlib.sha256(resolved.read_bytes()).hexdigest()

    @staticmethod
    def _validate_parameter(specification: SpeechParameterSpec, value: JsonValue) -> None:
        if specification.value_type == "boolean":
            if not isinstance(value, bool):
                raise SpeechValidationError(f"{specification.name} must be boolean")
            return
        if specification.value_type == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                raise SpeechValidationError(f"{specification.name} must be an integer")
        elif specification.value_type == "float" and (
            not isinstance(value, (int, float)) or isinstance(value, bool)
        ):
            raise SpeechValidationError(f"{specification.name} must be numeric")
        number = float(cast(int | float, value))
        if specification.minimum is not None and number < specification.minimum:
            raise SpeechValidationError(
                f"{specification.name} must be at least {specification.minimum}"
            )
        if specification.maximum is not None and number > specification.maximum:
            raise SpeechValidationError(
                f"{specification.name} must be at most {specification.maximum}"
            )


class DeterministicSpeechProvider:
    """Small CI provider implementing the public contract without a GPU."""

    manifest = PluginManifest(
        name="map.speech.fixture",
        version="1.0.0",
        roles=frozenset({ComponentRole.SPEECH_SYNTHESIS}),
    )

    def __init__(self, media_store: MediaStore, clock: RuntimeClock | None = None) -> None:
        self.media_store = media_store
        self.clock = clock or RuntimeClock()

    def capabilities(self) -> SpeechCapabilitySchema:
        return SpeechCapabilitySchema(
            provider_id=self.manifest.name,
            provider_version=self.manifest.version,
            checkpoint_id="deterministic-ci-fixture",
            parameters=(),
            max_text_length=2_000,
            seed_policy="deterministic fixture",
        )

    async def health(self) -> ComponentHealth:
        return ComponentHealth(ComponentStatus.HEALTHY, "ready")

    async def synthesize(self, request: SpeechSynthesisRequest) -> SynthesisResult:
        start = self.clock.now()
        sample_rate = 8_000
        frames = hashlib.sha256(request.text.encode("utf-8")).digest() * 50
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(1)
            wav.setframerate(sample_rate)
            wav.writeframes(frames)
        end = self.clock.now()
        media = await self.media_store.put(
            output.getvalue(), media_type="audio/wav", time_range=TimeRange(start, end)
        )
        return SynthesisResult(
            request_id=request.request_id,
            media=media,
            provider_id=self.manifest.name,
            provider_version=self.manifest.version,
            checkpoint_id="deterministic-ci-fixture",
            resolved_parameters={},
            seed=None,
            duration_seconds=len(frames) / sample_rate,
            audio_format="wav",
            sample_rate_hz=sample_rate,
            prompt_reference_hash=None,
            evidence_refs=request.evidence_refs,
        )
