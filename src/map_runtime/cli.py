"""Command-line entry point."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from map_runtime.buffers import BufferItem, RingBuffer
from map_runtime.camera import OpenCVCameraSource
from map_runtime.clock import RuntimeClock
from map_runtime.config import RuntimeConfig
from map_runtime.contracts import ComponentHealth
from map_runtime.demo import RecordingConsumer, SyntheticSource
from map_runtime.event_store import SQLiteEventStore
from map_runtime.live import LiveRuntime
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.replay import ReplayWorkbench, UnifiedTimeline, latest_health
from map_runtime.runtime import MapRuntime


async def _run_demo() -> int:
    runtime = MapRuntime()
    source = SyntheticSource()
    consumer = RecordingConsumer()
    runtime.register_source(source)
    runtime.register_consumer(consumer)
    async with runtime:
        pass
    if len(consumer.events) != 1:
        raise RuntimeError("demo consumer did not receive exactly one event")
    print(json.dumps(consumer.events[0].to_dict(), indent=2, sort_keys=True))
    return 0


def _print_health(health: Mapping[str, ComponentHealth]) -> None:
    for name, value in health.items():
        status = value.status.value
        message = value.message
        print(f"{name:.<24} {status}{f' ({message})' if message else ''}")


async def _run_live(config_path: Path, seconds: float) -> int:
    config = RuntimeConfig.load(config_path)
    runtime = LiveRuntime(config)
    manifest = runtime.sessions.current
    assert manifest is not None
    print(f"MAP Session Started: {manifest.session_id}")
    async with runtime:
        _print_health(await runtime.refresh_health())
        await asyncio.sleep(seconds)
        _print_health(await runtime.refresh_health())
        print(f"Events published: {runtime.bus.published}")
    return 0 if any(item.status.value == "healthy" for item in runtime.health.values()) else 1


async def _camera_smoke(device_index: int) -> int:
    with TemporaryDirectory(prefix="map-camera-smoke-") as temporary:
        root = Path(temporary)
        clock = RuntimeClock("map.camera-smoke")
        store = FilesystemMediaStore(root / "media")
        source = OpenCVCameraSource("camera-smoke", clock, store, device_index=device_index)
        await source.initialize({})
        info = source.open()
        first = await source.capture_one()
        reference = first.evidence_refs[0].media
        assert reference is not None
        captured_range = first.evidence_refs[0].time_range
        assert captured_range is not None
        content = await store.read(reference)
        buffer: RingBuffer[object] = RingBuffer(max_items=2)
        buffer.append(BufferItem(first.event_id, first.timestamp, reference, len(content)))
        matches = store.query(
            captured_range.start.monotonic_ns,
            captured_range.end.monotonic_ns,
        )
        await source.stop()
        reopened = source.open()
        second = await source.capture_one()
        await source.stop()
        print(
            json.dumps(
                {
                    "device_index": device_index,
                    "native_resolution": [info.width, info.height],
                    "reported_fps": info.fps,
                    "first_frame_bytes": len(content),
                    "timestamp_clock": first.timestamp.clock_id,
                    "buffer_items": len(buffer.items()),
                    "window_matches": len(matches),
                    "clean_reopen": reopened.width > 0 and second.event_type == "map.camera.frame",
                },
                indent=2,
            )
        )
    return 0


async def _build_replay(session_dir: Path, output: Path | None) -> int:
    store_path = session_dir / "events.sqlite3"
    if not store_path.is_file():
        raise FileNotFoundError(f"event store not found: {store_path}")
    store = SQLiteEventStore(store_path)
    try:
        events = await store.query()
    finally:
        store.close()
    target = output or session_dir / "replay.html"
    ReplayWorkbench(UnifiedTimeline(events), health=latest_health(events)).write(target)
    print(f"Replay written: {target.resolve()}")
    print(f"Timeline events: {len(events)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="map-runtime",
        description="Modular Attention and Perception Runtime",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("demo", help="run the M0 source-to-consumer proof")
    run = subcommands.add_parser("run", help="start configured real providers and report health")
    run.add_argument("config", type=Path)
    run.add_argument("--seconds", type=float, default=5.0)
    camera = subcommands.add_parser("camera-smoke", help="run the real camera checkpoint")
    camera.add_argument("--device-index", type=int, default=0)
    replay = subcommands.add_parser("replay", help="build a local replay workbench")
    replay.add_argument("session_dir", type=Path)
    replay.add_argument("--output", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "demo":
        return asyncio.run(_run_demo())
    if args.command == "run":
        return asyncio.run(_run_live(args.config, args.seconds))
    if args.command == "camera-smoke":
        return asyncio.run(_camera_smoke(args.device_index))
    if args.command == "replay":
        return asyncio.run(_build_replay(args.session_dir, args.output))
    raise AssertionError(f"unhandled command: {args.command}")
