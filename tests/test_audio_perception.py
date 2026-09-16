import asyncio
import io
import wave
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from map_runtime.audio_perception import (
    AudioPerceptionPipeline,
    FasterWhisperTranscriptionProvider,
    VoiceActivityResult,
)
from map_runtime.clock import RuntimeClock
from map_runtime.contracts import (
    ComponentHealth,
    ComponentRole,
    ComponentStatus,
    Confidence,
    EventEnvelope,
    EvidenceReference,
    Observation,
    PluginManifest,
    TimelinePoint,
    TimeRange,
)
from map_runtime.media_store import FilesystemMediaStore


def _wav(sample: int, *, frames: int = 4_000) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(int(sample).to_bytes(2, "little", signed=True) * frames)
    return output.getvalue()


class FakeVad:
    def __init__(self, decisions):
        self.decisions = iter(decisions)

    def analyze_pcm16(self, content):
        assert content
        return next(self.decisions)

    def reset(self):
        pass

    def health(self):
        return ComponentHealth(ComponentStatus.HEALTHY, "fake VAD")


class FakeTranscription:
    manifest = PluginManifest(
        "fake.transcription", "1.0.0", frozenset({ComponentRole.PERCEPTION})
    )

    def __init__(self, clock):
        self.clock = clock

    async def transcribe(self, audio):
        return (
            Observation(
                "observation-1",
                "session",
                self.manifest.name,
                "speech.transcript",
                audio.time_range.end,
                Confidence(0.9),
                {"text": "hello MAP"},
                (EvidenceReference("media", audio.uri, audio.time_range, audio),),
            ),
        )

    async def health(self):
        return ComponentHealth(ComponentStatus.HEALTHY, "fake transcription")


def test_audio_pipeline_publishes_shared_speech_state_and_transcript(tmp_path: Path) -> None:
    async def scenario():
        clock = RuntimeClock("audio-test")
        store = FilesystemMediaStore(tmp_path / "media")
        vad = FakeVad(
            (
                VoiceActivityResult(True, True, False),
                VoiceActivityResult(True, False, False),
                VoiceActivityResult(False, False, True),
            )
        )
        pipeline = AudioPerceptionPipeline(
            "session", clock, store, vad, FakeTranscription(clock), pre_roll_chunks=1
        )
        published = []

        async def publish(event):
            published.append(event)

        await pipeline.initialize()
        await pipeline.start(publish)
        for index in range(3):
            start = TimelinePoint(
                datetime(2026, 9, 16, tzinfo=UTC) + timedelta(milliseconds=250 * index),
                index * 250_000_000,
                "audio-test",
            )
            end = TimelinePoint(
                start.wall_time + timedelta(milliseconds=250),
                start.monotonic_ns + 250_000_000,
                "audio-test",
            )
            interval = TimeRange(start, end)
            media = await store.put(_wav(100 + index), media_type="audio/wav", time_range=interval)
            event = EventEnvelope.new(
                timestamp=end,
                source="map.microphone.sounddevice",
                type="map.microphone.chunk",
                session_id="session",
                evidence=(EvidenceReference("media", media.uri, interval, media),),
            )
            await pipeline.handle(event)
        await pipeline.stop()
        return published, store

    published, store = asyncio.run(scenario())
    assert [event.event_type for event in published] == [
        "map.speech.started",
        "map.speech.ended",
        "map.speech.transcript",
    ]
    assert published[0].payload["speaking"] is True
    assert published[1].payload["speaking"] is False
    assert published[2].payload["text"] == "hello MAP"
    utterance = published[1].evidence_refs[0].media
    assert utterance is not None
    with wave.open(io.BytesIO(asyncio.run(store.read(utterance))), "rb") as reader:
        assert reader.getnframes() == 12_000


def test_faster_whisper_provider_returns_provenance_complete_observation(tmp_path: Path) -> None:
    class FakeModel:
        def transcribe(self, path, **settings):
            assert Path(path).is_file()
            assert settings["language"] == "en"
            segments = [
                SimpleNamespace(
                    text="hello", start=0.0, end=0.5, no_speech_prob=0.1, avg_logprob=-0.2
                )
            ]
            return segments, SimpleNamespace(language="en", language_probability=0.98)

    created = []

    def factory(*args, **kwargs):
        created.append((args, kwargs))
        return FakeModel()

    async def scenario():
        clock = RuntimeClock("whisper-test")
        store = FilesystemMediaStore(tmp_path / "media")
        point = clock.now()
        media = await store.put(
            _wav(500), media_type="audio/wav", time_range=TimeRange(point, point)
        )
        provider = FasterWhisperTranscriptionProvider(
            "session", clock, store, model_factory=factory
        )
        await provider.initialize(warmup=True)
        observations = await provider.transcribe(media)
        return observations, await provider.health()

    observations, health = asyncio.run(scenario())
    assert created[0][0] == ("large-v3-turbo",)
    assert observations[0].payload["text"] == "hello"
    assert observations[0].evidence[0].media is not None
    assert health.status == ComponentStatus.HEALTHY
