"""APE-style caller using only the public MAP speech and output contracts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from map_runtime.audio_output import SoundDeviceOutputProvider
from map_runtime.contracts import SpeechSynthesisRequest
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.speech import DeterministicSpeechProvider


async def main() -> None:
    root = Path(__file__).resolve().parents[1]
    fixture = json.loads((root / "fixtures/speech/request-v1.json").read_text(encoding="utf-8"))
    request = SpeechSynthesisRequest.from_dict(fixture)
    store = FilesystemMediaStore(root / "sessions/ape-voice-example/media")
    speech = DeterministicSpeechProvider(store)
    result = await speech.synthesize(request)
    print(result.media.uri)

    # A real ReSpeaker playback application uses the same public seam:
    # output = SoundDeviceOutputProvider(device="ReSpeaker")
    # await output.initialize()
    # await output.emit(await store.read(result.media), media_type=result.media.media_type)
    _ = SoundDeviceOutputProvider


if __name__ == "__main__":
    asyncio.run(main())
