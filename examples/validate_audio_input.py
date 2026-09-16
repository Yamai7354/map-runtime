"""Validate MAP's real Silero and faster-whisper providers against a local WAV."""

from __future__ import annotations

import argparse
import asyncio
import json
import wave
from pathlib import Path

from map_runtime.audio_perception import (
    FasterWhisperTranscriptionProvider,
    SileroVoiceActivityDetector,
)
from map_runtime.clock import RuntimeClock
from map_runtime.contracts import TimeRange
from map_runtime.media_store import FilesystemMediaStore


async def run(audio_path: Path, vad_model: Path, output: Path) -> None:
    clock = RuntimeClock("map.audio-smoke")
    store = FilesystemMediaStore(output)
    content = audio_path.read_bytes()
    point = clock.now()
    media = await store.put(content, media_type="audio/wav", time_range=TimeRange(point, point))

    detector = SileroVoiceActivityDetector(vad_model)
    detector.initialize()
    transitions: list[str] = []
    with wave.open(str(audio_path), "rb") as reader:
        if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (16_000, 1, 2):
            raise ValueError("validation input must be 16 kHz mono PCM16 WAV")
        while pcm := reader.readframes(512):
            decision = detector.analyze_pcm16(pcm)
            if decision.started:
                transitions.append("started")
            if decision.ended:
                transitions.append("ended")
    for _ in range(20):
        decision = detector.analyze_pcm16(bytes(1_024))
        if decision.ended:
            transitions.append("ended")
            break

    transcription = FasterWhisperTranscriptionProvider(
        "audio-smoke", clock, store, model_name="large-v3-turbo"
    )
    await transcription.initialize(warmup=True)
    observations = await transcription.transcribe(media)
    print(
        json.dumps(
            {
                "vad": detector.health().details,
                "transitions": transitions,
                "transcription": dict(observations[0].payload),
                "transcription_health": (await transcription.health()).details,
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument(
        "--vad-model", type=Path, default=Path("models/speech/silero_vad.onnx")
    )
    parser.add_argument("--output", type=Path, default=Path("sessions/audio-input-smoke"))
    arguments = parser.parse_args()
    asyncio.run(run(arguments.audio, arguments.vad_model, arguments.output))


if __name__ == "__main__":
    main()
