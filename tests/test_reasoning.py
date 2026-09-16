import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from map_runtime.contracts import (
    ComponentHealth,
    ComponentStatus,
    EventEnvelope,
    TimelinePoint,
    TimeRange,
)
from map_runtime.event_store import SQLiteEventStore
from map_runtime.media_store import FilesystemMediaStore
from map_runtime.reasoning import (
    EvidenceExpander,
    EvidenceExpansionRequest,
    MARReasoningConsumer,
    MultimodalContextAssembler,
)


def event(source: str, event_type: str, ns: int, confidence: float = 1.0) -> EventEnvelope:
    return EventEnvelope.new(
        timestamp=TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), ns, "clock"),
        source=source,
        type=event_type,
        session_id="session",
        confidence=confidence,
    )


def test_context_assembler_includes_health_uncertainty_and_missing_streams() -> None:
    trigger = event("usb", "map.device.reset", 10, 0.8)
    camera = event("camera", "map.camera.frame", 9)
    context = asyncio.run(
        MultimodalContextAssembler().assemble(
            trigger,
            (camera, trigger),
            health={"camera": ComponentHealth(ComponentStatus.HEALTHY)},
            attention_state={"mode": "burst"},
            expected_streams=frozenset({"camera", "usb", "serial"}),
        )
    )
    assert context.nearby_events == (camera, trigger)
    assert context.missing_streams == ("serial",)
    assert len(context.uncertainty) == 2
    assert context.source_health["camera"]["status"] == "healthy"


def test_mar_adapter_uses_real_request_shape_and_returns_expansion_requests(monkeypatch) -> None:
    class FakeRunRequest:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)
            self.run_id = "run-1"

    monkeypatch.setitem(
        __import__("sys").modules,
        "agent_runtime",
        SimpleNamespace(RunRequest=FakeRunRequest),
    )

    class Runtime:
        async def run(self, request):
            assert request.agent_id == "hardware-debugger"
            assert request.metadata["source"] == "map-runtime"
            return SimpleNamespace(
                run_id=request.run_id,
                status=SimpleNamespace(value="succeeded"),
                output={
                    "evidence_requests": [
                        {
                            "kind": "nearby_streams",
                            "before_seconds": 10,
                            "source_ids": ["camera"],
                        }
                    ]
                },
                diagnostics={"ok": True},
            )

    trigger = event("usb", "map.device.reset", 10)
    context = asyncio.run(MultimodalContextAssembler().assemble(trigger, (trigger,)))
    result = asyncio.run(
        MARReasoningConsumer(Runtime(), agent_id="hardware-debugger").reason(context)
    )
    assert result.status == "succeeded"
    assert result.evidence_requests == (
        EvidenceExpansionRequest("nearby_streams", 10, 5, source_ids=("camera",)),
    )


def test_evidence_expander_returns_nearby_events_and_media(tmp_path) -> None:
    async def scenario() -> None:
        event_store = SQLiteEventStore(tmp_path / "events.sqlite3")
        media_store = FilesystemMediaStore(tmp_path / "media")
        anchor = event("usb", "map.device.reset", 10_000_000_000)
        nearby = event("camera", "map.camera.frame", 9_000_000_000)
        distant = event("serial", "map.serial.message", 1)
        for item in (anchor, nearby, distant):
            await event_store.append(item)
        interval = TimeRange(nearby.timestamp, anchor.timestamp)
        await media_store.put(b"frame", media_type="image/jpeg", time_range=interval)
        expansion = await EvidenceExpander(event_store, media_store).expand(
            EvidenceExpansionRequest("nearby_streams", 2, 2), anchor=anchor
        )
        assert {item.event_id for item in expansion.events} == {
            anchor.event_id,
            nearby.event_id,
        }
        assert len(expansion.media) == 1
        event_store.close()

    asyncio.run(scenario())
