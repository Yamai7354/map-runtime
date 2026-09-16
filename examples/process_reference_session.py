"""Run a retained XIAO session through real KGK and MAR adapters."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from agent_runtime import AgentDefinition, AgentRegistry, AgentRuntime
from agent_runtime.kernel import ExecutionOutcome
from kgk import KnowledgeGraphKernel

from map_runtime.event_store import SQLiteEventStore
from map_runtime.knowledge import KGKKnowledgeProvider
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.reasoning import MARReasoningConsumer
from map_runtime.reference_workflow import ReferenceSessionProcessor
from map_runtime.replay import ReplayWorkbench, UnifiedTimeline, latest_health


class EvidenceReviewExecutor:
    async def execute(self, context):
        trigger = context.request.input["trigger_event"]
        return ExecutionOutcome.ok(
            {
                "summary": f"reviewed {trigger['event_type']}",
                "evidence_requests": [
                    {
                        "kind": "nearby_streams",
                        "before_seconds": 15,
                        "after_seconds": 5,
                        "source_ids": ["map.camera.opencv", "map.serial", "map.usb.serial-devices"],
                    }
                ],
            }
        )


async def run(session_dir: Path) -> None:
    session_id = session_dir.name
    store = SQLiteEventStore(session_dir / "events.sqlite3")
    media = FilesystemMediaStore(session_dir / "media")
    knowledge = KGKKnowledgeProvider(KnowledgeGraphKernel())
    registry = AgentRegistry()
    registry.register(
        AgentDefinition(id="map-evidence-reviewer", execution_strategy=EvidenceReviewExecutor())
    )
    reasoner = MARReasoningConsumer(
        AgentRuntime(agent_resolver=registry), agent_id="map-evidence-reviewer"
    )
    report = await ReferenceSessionProcessor(
        store, media, knowledge=knowledge, reasoner=reasoner
    ).process_reset(session_id)
    events = await store.query(session_id=session_id)
    ReplayWorkbench(UnifiedTimeline(events), health=latest_health(events)).write(
        session_dir / "replay.html"
    )
    output = {
        **asdict(report),
        "reasoning_result": {
            "run_id": report.reasoning_result.run_id,
            "status": report.reasoning_result.status,
            "output": report.reasoning_result.output,
            "diagnostics": report.reasoning_result.diagnostics,
        },
        "replay": str((session_dir / "replay.html").resolve()),
    }
    (session_dir / "reference-e2e.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    print(json.dumps(output, indent=2))
    store.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("session_dir", type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.session_dir.resolve()))


if __name__ == "__main__":
    main()
