# Chatterbox Turbo Provider

- Checkpoint: `ResembleAI/chatterbox-turbo`
- Installed package verified: `chatterbox-tts==0.1.7`
- Current audio-stack device: NVIDIA GeForce RTX 3060 (`CUDA_DEVICE_ORDER=PCI_BUS_ID`, index `0`)
- Historical identity-stability acceptance device: NVIDIA GeForce RTX 2080 Ti
- Integration mode: optional direct Python adapter; no Docker or remote inference

## Verified contract

The installed `ChatterboxTurboTTS.generate` implementation actually consumes `text`, `audio_prompt_path`, `temperature`, `top_p`, `top_k`, `repetition_penalty`, and `norm_loudness`. MAP applies the profile's nonzero seed to Python, NumPy, and PyTorch immediately before the serialized generation call, matching the official Turbo demo.

The implementation accepts but explicitly ignores `exaggeration`, `cfg_weight`, and `min_p`. MAP publishes that fact in its capability schema and rejects requests containing those settings. This prevents a caller from believing a control was applied when it was not.

Supported contract tags for the first adapter are `[cough]`, `[laugh]`, `[chuckle]`, and `[sigh]`. MAP passes prepared text through unchanged and never inserts a tag.

## Identity and expression boundary

The character runtime (planned as APE; now CRS, not yet connected to MAP) supplies an opaque voice-profile ID and optional `ExpressiveVoiceIntent`. The adapter resolves that ID locally to a reference clip, nonzero seed, and sampling defaults. MAP never receives an agent ID, character name, personality, feeling, belief, or relationship state.

Turbo 0.1.7 has no verified numeric mapping for the frozen semantic intent dimensions. Active dimensions therefore produce explicit result warnings while prepared text and supported tags remain unchanged.

## Real acceptance result

The opt-in GPU test generated four local clips from the checkpoint's built-in reference: two with seed `41903` reset before each call and two without a reset. Identity stability is measured as cosine similarity between the model's own voice-encoder embeddings, with a predeclared pass threshold of `0.90`.

- fixed-seed similarity: `0.999999999999797`
- random-seed similarity: `0.8793353087608383`
- fixed-seed duration: `2.68 s` on both runs
- random-seed durations: `2.68 s` and `2.56 s`

WAV hashes differed even for the fixed-seed pair, so byte identity is deliberately not the acceptance criterion. The retained local report is `sessions/chatterbox-turbo-acceptance-20260916/metrics.json`.

## Observer lifecycle and playback acceptance

On 2026-09-19, a separate controlled smoke loaded Chatterbox Turbo 0.1.7 on
the RTX 3060, synthesized a 2.44-second 24 kHz clip, and completed blocking
sounddevice playback on Windows output device 5 (`Speakers (Realtek(R)
Audio)`) through Event Observer's `MapOutputObservationBinding`.

The retained trace contains exactly synthesis started/completed followed by
playback started/completed, with strict causation links, four successful bus
deliveries, zero bus failures, a healthy Observer checkpoint, and no prepared
text or voice-profile ID in the report or ledger. The WAV SHA-256 is
`d9fbe3a3558e883473b4918f9c15217b249dada8add41bbe417e8beb817e4f02`.
Evidence is retained under
`sessions/observer-output-smoke-20260919/`.

This is driver/device-call proof rather than microphone or loopback capture of
the acoustic result. It also used Realtek speakers, not a ReSpeaker output
endpoint. Production-host construction remains separate.

Run the same check in an environment containing the pinned package:

```powershell
python examples/validate_chatterbox_turbo.py --output sessions/chatterbox-acceptance
```

On Windows, MAP resolves Torch and Torchaudio from the CUDA 12.4 PyTorch index. The voice extra also
pins Setuptools below 81 because `resemble-perth==1.0.1` still imports `pkg_resources`. Without these
constraints, an ordinary sync can silently install CPU-only Torch or make the watermarker unavailable.
