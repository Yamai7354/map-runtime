"""Opt-in GPU acceptance test for the pinned Chatterbox Turbo provider.

Run this with the Python environment that contains chatterbox-tts. It writes
local WAV evidence plus a JSON metrics report; it is not part of the CI suite.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from chatterbox.tts_turbo import ChatterboxTurboTTS


def set_seed(seed: int) -> None:
    torch.manual_seed(seed)
    torch.cuda.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    random.seed(seed)
    np.random.seed(seed)


def cosine(left: np.ndarray, right: np.ndarray) -> float:
    left_flat = left.reshape(-1).astype(np.float64)
    right_flat = right.reshape(-1).astype(np.float64)
    denominator = np.linalg.norm(left_flat) * np.linalg.norm(right_flat)
    return float(np.dot(left_flat, right_flat) / denominator)


def resample_linear(audio: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    """Avoid VoiceEncoder's optional resampy path in the pinned environment."""
    target_length = round(len(audio) * target_rate / source_rate)
    source_positions = np.arange(len(audio), dtype=np.float64)
    target_positions = np.linspace(0, len(audio) - 1, target_length)
    return np.interp(target_positions, source_positions, audio).astype(np.float32)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--seed", type=int, default=41_903)
    parser.add_argument("--reference", type=Path)
    parser.add_argument(
        "--text",
        default="MAP runtime speech output is ready [chuckle].",
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    model = ChatterboxTurboTTS.from_pretrained(args.device)
    reference = str(args.reference.resolve()) if args.reference else None
    settings = {
        "temperature": 0.8,
        "top_p": 0.95,
        "top_k": 1_000,
        "repetition_penalty": 1.2,
        "norm_loudness": True,
    }
    records: list[dict[str, object]] = []
    embeddings: dict[str, np.ndarray] = {}
    for label, seed in (("fixed-1", args.seed), ("fixed-2", args.seed), ("random-1", 0), ("random-2", 0)):
        if seed:
            set_seed(seed)
        waveform = model.generate(args.text, audio_prompt_path=reference, **settings)
        audio = waveform.squeeze().detach().cpu().numpy().astype(np.float32, copy=False)
        target = args.output / f"{label}.wav"
        sf.write(target, audio, model.sr, format="WAV", subtype="PCM_16")
        encoder_audio = resample_linear(audio, model.sr, model.ve.hp.sample_rate)
        embeddings[label] = model.ve.embeds_from_wavs(
            [encoder_audio], sample_rate=model.ve.hp.sample_rate
        )
        records.append(
            {
                "label": label,
                "seed": seed,
                "path": str(target.resolve()),
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "duration_seconds": len(audio) / model.sr,
            }
        )

    fixed_cosine = cosine(embeddings["fixed-1"], embeddings["fixed-2"])
    random_cosine = cosine(embeddings["random-1"], embeddings["random-2"])
    report = {
        "checkpoint": "ResembleAI/chatterbox-turbo",
        "package_version": "0.1.7",
        "device": args.device,
        "text": args.text,
        "reference": reference or "checkpoint builtin",
        "settings": settings,
        "identity_metric": "cosine similarity of Chatterbox voice-encoder embeddings",
        "identity_stability_threshold": 0.90,
        "fixed_seed_cosine": fixed_cosine,
        "random_seed_cosine": random_cosine,
        "fixed_seed_within_threshold": fixed_cosine >= 0.90,
        "records": records,
    }
    report_path = args.output / "metrics.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["fixed_seed_within_threshold"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
