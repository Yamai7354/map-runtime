"""Command-line entry point."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence

from map_runtime.demo import RecordingConsumer, SyntheticSource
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="map-runtime",
        description="Modular Attention and Perception Runtime",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("demo", help="run the M0 source-to-consumer proof")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "demo":
        return asyncio.run(_run_demo())
    raise AssertionError(f"unhandled command: {args.command}")
