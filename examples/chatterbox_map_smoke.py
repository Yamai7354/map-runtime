"""Generate one real clip through MAP's direct Chatterbox Turbo adapter."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from map_runtime.contracts import SpeechSynthesisRequest, VoiceProfileReference
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.speech import ChatterboxTurboProvider, ChatterboxVoiceProfile


async def run(output: Path, text: str) -> None:
    profile = ChatterboxVoiceProfile("reference-default", None, seed=41_903)
    provider = ChatterboxTurboProvider(
        FilesystemMediaStore(output),
        {profile.profile_id: profile},
        default_profile_id=profile.profile_id,
    )
    await provider.initialize()
    print(dict((await provider.health()).details))
    result = await provider.synthesize(
        SpeechSynthesisRequest(
            text=text,
            voice=VoiceProfileReference(profile.profile_id),
        )
    )
    print(result.media.uri)
    print(f"duration={result.duration_seconds:.3f}s seed={result.seed}")
    await provider.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--text", default="MAP's Chatterbox Turbo adapter is ready [chuckle].")
    args = parser.parse_args()
    asyncio.run(run(args.output, args.text))


if __name__ == "__main__":
    main()
