import asyncio
import json
from pathlib import Path

import pytest

from map_runtime.contracts import (
    ExpressiveVoiceIntent,
    SpeechSynthesisRequest,
    VoiceProfileReference,
)
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.speech import (
    ChatterboxTurboProvider,
    ChatterboxVoiceProfile,
    DeterministicSpeechProvider,
    SpeechValidationError,
)


def profiles(tmp_path: Path) -> dict[str, ChatterboxVoiceProfile]:
    result = {}
    for index, name in enumerate(("voice-a", "voice-b", "voice-c"), start=1):
        reference = tmp_path / f"{name}.wav"
        reference.write_bytes(f"fixture-{name}".encode())
        result[name] = ChatterboxVoiceProfile(name, reference, seed=1_000 + index)
    return result


def provider(tmp_path: Path) -> ChatterboxTurboProvider:
    return ChatterboxTurboProvider(
        FilesystemMediaStore(tmp_path / "media"),
        profiles(tmp_path),
        default_profile_id="voice-a",
    )


def test_speech_request_round_trips_as_shared_fixture() -> None:
    fixture_path = Path(__file__).resolve().parents[1] / "fixtures/speech/request-v1.json"
    encoded = json.loads(fixture_path.read_text(encoding="utf-8"))
    request = SpeechSynthesisRequest.from_dict(encoded)
    restored = SpeechSynthesisRequest.from_dict(encoded)
    assert restored == request
    assert request.to_dict() == encoded
    assert "agent" not in json.dumps(encoded).lower()
    assert "character" not in json.dumps(encoded).lower()


def test_three_opaque_profiles_resolve_to_distinct_prompt_hashes(tmp_path: Path) -> None:
    adapter = provider(tmp_path)
    hashes = {
        adapter.resolve(
            SpeechSynthesisRequest(text="Same text.", voice=VoiceProfileReference(profile_id))
        ).prompt_reference_hash
        for profile_id in ("voice-a", "voice-b", "voice-c")
    }
    assert len(hashes) == 3


@pytest.mark.parametrize("parameter", ["exaggeration", "cfg_weight", "min_p"])
def test_turbo_ignored_controls_are_rejected_explicitly(tmp_path: Path, parameter: str) -> None:
    adapter = provider(tmp_path)
    with pytest.raises(SpeechValidationError, match="accepted but ignored"):
        adapter.resolve(
            SpeechSynthesisRequest(text="Test.", provider_parameters={parameter: 0.5})
        )


def test_unknown_tags_and_profile_seed_override_are_rejected(tmp_path: Path) -> None:
    adapter = provider(tmp_path)
    with pytest.raises(SpeechValidationError, match="unsupported paralinguistic"):
        adapter.resolve(SpeechSynthesisRequest(text="Hello [whisper]."))
    with pytest.raises(SpeechValidationError, match="profile-controlled"):
        adapter.resolve(
            SpeechSynthesisRequest(text="Hello.", provider_parameters={"seed_num": 77})
        )


def test_unmapped_semantic_intent_is_reported_not_silently_applied(tmp_path: Path) -> None:
    resolved = provider(tmp_path).resolve(
        SpeechSynthesisRequest(text="Hello.", intent=ExpressiveVoiceIntent(energy=0.6))
    )
    assert resolved.provider_parameters["temperature"] == 0.8
    assert "no verified Turbo mapping" in resolved.warnings[0]


def test_deterministic_provider_writes_local_audio(tmp_path: Path) -> None:
    store = FilesystemMediaStore(tmp_path / "media")
    fixture = DeterministicSpeechProvider(store)
    request = SpeechSynthesisRequest(text="Contract smoke test.", request_id="fixture")
    first = asyncio.run(fixture.synthesize(request))
    second = asyncio.run(fixture.synthesize(request))
    assert first.media.sha256 == second.media.sha256
    assert asyncio.run(store.read(first.media)).startswith(b"RIFF")


def test_capabilities_publish_real_turbo_controls(tmp_path: Path) -> None:
    capability = provider(tmp_path).capabilities()
    names = {item.name for item in capability.parameters}
    assert names == {
        "temperature",
        "top_p",
        "top_k",
        "repetition_penalty",
        "norm_loudness",
        "seed_num",
    }
    assert capability.supported_tags == ("cough", "laugh", "chuckle", "sigh")
    assert capability.unsupported_parameters["min_p"].endswith("0.1.7")
