# ReSpeaker/XIAO Reference Implementation

The reference composition is configured in `examples/respeaker-xiao.toml` and joins these real local streams on one session clock:

- Rocketfish camera at index `0`;
- Rocketfish microphone at input device `1`, 16 kHz mono for the current Windows capture checkpoint;
- XIAO serial on `COM5`, 115200 baud;
- USB serial identity VID `0x303A`, PID `0x1001`;
- a read-only terminal/log tail;
- local primary-monitor screen capture.

The serial and USB providers reconnect without restarting MAP. Sources remain isolated: loss of one provider changes its health without stopping the remaining capture paths.

## Shared speech perception

The Voice Lab trial stack is now represented directly in MAP:

1. PCM16 microphone chunks enter the local MediaStore.
2. Silero VAD runs on CPU and publishes shared start/end events.
3. The completed utterance is retained as one evidence object.
4. faster-whisper `large-v3-turbo` transcribes it on the RTX 3060.
5. `map.speech.transcript` retains the text, segment timing, confidence metrics, model identity,
   compute route, and source-audio evidence.

The VAD path remains live if Whisper is busy. A CUDA runtime error degrades only transcription and
causes an explicit CPU/int8 retry. Character agents should subscribe to MAP's speech events instead
of loading their own copies of Silero. (This was written for APE's three agents; APE was retired in
November 2026 and CRS does not yet consume MAP speech events.)

The current generic source still captures the enumerated Windows microphone. Migrating the XIAO's
Wi-Fi audio WebSocket transport and playback transport from Voice Lab is a separate hardware-adapter
step; MAP does not claim that transport has moved merely because the model stack has.

## State machines

`XiaoResetStateMachine` recognizes loss, return, serial boot, and firmware readiness even when Windows reports serial loss/return before or after the matching USB event. Its completed `map.device.reset` interpretation retains every contributing event ID and evidence reference.

`FirmwareFlashStateMachine` tracks flash start, progress, command completion, USB reset, return, boot, and ready. Only a complete, ready sequence emits the promotable `map.firmware.flash.completed` interpretation.

## Physical observations

`PhysicalHardwareObserver` uses explicitly configured normalized ROIs and conservative OpenCV heuristics to report board presence, LED state/color, hand interaction, hardware motion, and USB-area change. These remain labeled observations with confidence and source-frame evidence; they are not promoted as certain facts.

## Real end-to-end gate

Session `session_45e0b91b74394affadb95a207abc4a9a` captured a physical XIAO unplug/replug while all six providers were healthy:

- 67 camera frames;
- 61 microphone chunks;
- 15 serial messages plus disconnect/reconnect;
- USB loss and return;
- 364 terminal lines;
- 35 screen frames.

The processor derived and pinned a provenance-complete `map.device.reset`, promoted the meaningful episode through the real in-memory KGK adapter, assembled multimodal context, invoked the real MAR runtime, handled MAR's nearby-stream request, returned 23 matching events and 41 media records, and regenerated the local replay workbench. The retained machine-readable report is `sessions/session_45e0b91b74394affadb95a207abc4a9a/reference-e2e.json`.

Run the processing stage against another retained session with KGK and MAR available:

```powershell
python examples/process_reference_session.py sessions/<session-id>
```
