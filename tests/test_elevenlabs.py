from __future__ import annotations

import asyncio
import io
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    ComponentStatus,
    SpeechSynthesisRequest,
    TimeRange,
    VoiceProfileReference,
)
from map_runtime.elevenlabs import (
    DEFAULT_VOICE_ID,
    ElevenLabsConfigurationError,
    ElevenLabsSpeechProvider,
    ElevenLabsTranscriptionProvider,
    default_client_factory,
)
from map_runtime.media_store import FilesystemMediaStore


class FakeTts:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def convert(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return iter([b"\x01\x00" * 100, b"\x02\x00" * 140])


class FakeStt:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def convert(self, **kwargs: Any) -> Any:
        name, handle, media_type = kwargs["file"]
        self.calls.append({**kwargs, "file": (name, handle.read(), media_type)})
        return SimpleNamespace(
            text=" hello map ",
            language_code="eng",
            language_probability=0.97,
            words=[SimpleNamespace(text="hello", start=0.0, end=0.4, type="word", speaker_id=None)],
        )


def _client(tts: FakeTts | None = None, stt: FakeStt | None = None) -> Any:
    return SimpleNamespace(text_to_speech=tts or FakeTts(), speech_to_text=stt or FakeStt())


def test_tts_returns_playable_pcm16_wav(tmp_path: Path) -> None:
    store = FilesystemMediaStore(tmp_path)
    tts = FakeTts()
    provider = ElevenLabsSpeechProvider(
        store,
        voice_ids={"meiling": "voice-meiling"},
        client_factory=lambda: _client(tts=tts),
    )

    result = asyncio.run(
        provider.synthesize(
            SpeechSynthesisRequest(
                text="Hello there.",
                voice=VoiceProfileReference("meiling"),
                provider_parameters={"stability": 0.4, "seed": 7},
            )
        )
    )

    call = tts.calls[0]
    assert call["voice_id"] == "voice-meiling"
    assert call["output_format"] == "pcm_24000"
    assert call["model_id"] == "eleven_v4"
    assert call["voice_settings"].stability == 0.4
    assert call["seed"] == 7
    assert result.media.media_type == "audio/wav"
    assert result.seed == 7
    with wave.open(io.BytesIO(asyncio.run(store.read(result.media))), "rb") as wav:
        assert (wav.getsampwidth(), wav.getnchannels(), wav.getframerate()) == (2, 1, 24_000)
        assert wav.getnframes() == 240
    assert asyncio.run(provider.health()).status == ComponentStatus.HEALTHY


def test_tts_defaults_to_premade_voice_and_rejects_unknown_parameter(tmp_path: Path) -> None:
    tts = FakeTts()
    provider = ElevenLabsSpeechProvider(
        FilesystemMediaStore(tmp_path), client_factory=lambda: _client(tts=tts)
    )
    asyncio.run(provider.synthesize(SpeechSynthesisRequest(text="Hi.")))
    assert tts.calls[0]["voice_id"] == DEFAULT_VOICE_ID
    assert "voice_settings" not in tts.calls[0]

    with pytest.raises(ValueError, match="unknown ElevenLabs parameter"):
        asyncio.run(
            provider.synthesize(
                SpeechSynthesisRequest(text="Hi.", provider_parameters={"speed": 1.2})
            )
        )


def test_stt_emits_speech_transcript_observation(tmp_path: Path) -> None:
    store = FilesystemMediaStore(tmp_path)
    clock = RuntimeClock()
    now = clock.now()
    audio = asyncio.run(store.put(b"RIFFfake", media_type="audio/wav", time_range=TimeRange(now, now)))
    stt = FakeStt()
    provider = ElevenLabsTranscriptionProvider(
        "session-1", store, keyterms=("MAP",), client_factory=lambda: _client(stt=stt), clock=clock
    )

    (observation,) = asyncio.run(provider.transcribe(audio))

    call = stt.calls[0]
    assert call["model_id"] == "scribe_v3"
    assert call["file"] == ("audio.wav", b"RIFFfake", "audio/wav")
    assert call["keyterms"] == ["MAP"]
    assert observation.type == "speech.transcript"
    assert observation.payload["text"] == "hello map"
    assert observation.confidence.value == pytest.approx(0.97)
    assert observation.evidence[0].media == audio


def test_missing_api_key_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(ElevenLabsConfigurationError, match="ELEVENLABS_API_KEY"):
        default_client_factory()
