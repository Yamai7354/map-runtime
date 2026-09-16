"""Unified local replay timeline and dependency-free HTML workbench."""

from __future__ import annotations

import html
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from map_runtime.contracts import ComponentHealth, ComponentStatus, EventEnvelope


def _lane(event: EventEnvelope) -> str:
    event_type = event.event_type
    if event_type.startswith("map.camera"):
        return "video"
    if event_type.startswith("map.microphone"):
        return "audio"
    if event_type.startswith("map.terminal"):
        return "terminal"
    if event_type.startswith("map.serial"):
        return "serial"
    if event_type.startswith("map.usb"):
        return "USB"
    if event.metadata.get("record_kind") == "observation":
        return "observations"
    return "events"


@dataclass(frozen=True, slots=True)
class TimelineItem:
    event: EventEnvelope
    lane: str
    start_ns: int
    end_ns: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "event": self.event.to_dict(),
            "lane": self.lane,
            "start_ns": self.start_ns,
            "end_ns": self.end_ns,
        }


class UnifiedTimeline:
    def __init__(self, events: Iterable[EventEnvelope]) -> None:
        items = []
        for event in events:
            end_ns = event.timestamp.monotonic_ns
            starts = [
                reference.time_range.start.monotonic_ns
                for reference in event.evidence_refs
                if reference.time_range is not None
            ]
            ends = [
                reference.time_range.end.monotonic_ns
                for reference in event.evidence_refs
                if reference.time_range is not None
            ]
            items.append(
                TimelineItem(
                    event,
                    _lane(event),
                    min(starts, default=end_ns),
                    max(ends, default=end_ns),
                )
            )
        self.items = tuple(sorted(items, key=lambda item: (item.start_ns, item.event.event_id)))

    def at(self, monotonic_ns: int, *, tolerance_ns: int = 0) -> tuple[TimelineItem, ...]:
        return tuple(
            item
            for item in self.items
            if item.start_ns - tolerance_ns <= monotonic_ns <= item.end_ns + tolerance_ns
        )

    def lanes(self) -> tuple[str, ...]:
        order = ("video", "audio", "terminal", "serial", "USB", "observations", "events")
        present = {item.lane for item in self.items}
        return tuple(lane for lane in order if lane in present)


class EvidenceInspector:
    def inspect(self, event: EventEnvelope) -> dict[str, Any]:
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "record_kind": event.metadata.get("record_kind", "event"),
            "confidence": event.confidence.value,
            "correlation_id": event.correlation_id,
            "causation_id": event.causation_id,
            "payload": event.payload,
            "evidence": [
                {
                    "kind": item.kind,
                    "reference": item.reference,
                    "time_range": (
                        {
                            "start_ns": item.time_range.start.monotonic_ns,
                            "end_ns": item.time_range.end.monotonic_ns,
                        }
                        if item.time_range
                        else None
                    ),
                    "media": item.media.uri if item.media else None,
                    "metadata": item.metadata,
                }
                for item in event.evidence_refs
            ],
            "provenance": {
                "source_id": event.source_id,
                "session_id": event.session_id,
                "schema_version": event.schema_version,
                "timestamp": event.timestamp.wall_time.isoformat(),
                "clock_id": event.timestamp.clock_id,
            },
        }


def latest_health(events: Iterable[EventEnvelope]) -> dict[str, ComponentHealth]:
    health: dict[str, ComponentHealth] = {}
    for event in events:
        if event.event_type != "map.health.status":
            continue
        component = event.payload.get("component")
        status = event.payload.get("status")
        if not isinstance(component, str) or not isinstance(status, str):
            continue
        try:
            parsed = ComponentStatus(status)
        except ValueError:
            continue
        message = event.payload.get("message")
        details = event.payload.get("details")
        health[component] = ComponentHealth(
            parsed,
            message if isinstance(message, str) else "",
            details if isinstance(details, dict) else {},
        )
    return health


class ReplayWorkbench:
    def __init__(
        self,
        timeline: UnifiedTimeline,
        *,
        health: dict[str, ComponentHealth] | None = None,
        buffer_state: dict[str, Any] | None = None,
        compute_state: dict[str, Any] | None = None,
    ) -> None:
        self.timeline = timeline
        self.health = health or {}
        self.buffer_state = buffer_state or {}
        self.compute_state = compute_state or {}

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.render(), encoding="utf-8")
        return path

    def render(self) -> str:
        inspector = EvidenceInspector()
        payload = {
            "items": [
                {**item.to_dict(), "inspection": inspector.inspect(item.event)}
                for item in self.timeline.items
            ],
            "lanes": self.timeline.lanes(),
            "health": {
                name: {
                    "status": value.status.value,
                    "message": value.message,
                    "details": value.details,
                }
                for name, value in self.health.items()
            },
            "buffers": self.buffer_state,
            "compute": self.compute_state,
        }
        data = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
        title = html.escape("MAP Replay Workbench")
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{title}</title><style>
:root{{--bg:#0d1117;--panel:#161b22;--line:#30363d;--text:#e6edf3;--muted:#8b949e;--accent:#2f81f7}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:14px system-ui}}
header{{padding:18px 24px;border-bottom:1px solid var(--line)}}main{{display:grid;grid-template-columns:2fr 1fr;min-height:calc(100vh - 64px)}}
#timeline{{padding:20px;overflow:auto}}#inspector{{padding:20px;border-left:1px solid var(--line);background:var(--panel);overflow:auto}}
.lane{{display:grid;grid-template-columns:110px 1fr;gap:12px;margin:8px 0}}.lane-name{{color:var(--muted);text-transform:uppercase}}
.event{{display:inline-block;margin:2px;padding:6px 9px;border:1px solid var(--line);border-radius:6px;background:var(--panel);cursor:pointer}}
.event:hover,.event.selected{{border-color:var(--accent)}}pre{{white-space:pre-wrap;word-break:break-word;color:var(--text)}}
.health{{display:grid;grid-template-columns:1fr auto;gap:8px;padding:5px 0;border-bottom:1px solid var(--line)}}
</style></head><body><header><h1>{title}</h1><div id="moment"></div></header>
<main><section id="timeline"></section><aside id="inspector"><h2>Evidence Inspector</h2><p>Select an event.</p><h2>Runtime Health</h2><div id="health"></div></aside></main>
<script>const DATA={data};
const timeline=document.querySelector('#timeline'), inspector=document.querySelector('#inspector'), moment=document.querySelector('#moment');
for(const lane of DATA.lanes){{const row=document.createElement('div');row.className='lane';row.innerHTML=`<div class="lane-name">${{lane}}</div><div></div>`;const track=row.lastElementChild;
for(const item of DATA.items.filter(x=>x.lane===lane)){{const button=document.createElement('button');button.className='event';button.textContent=item.event.event_type;button.onclick=()=>{{document.querySelectorAll('.event').forEach(x=>x.classList.remove('selected'));button.classList.add('selected');moment.textContent=item.event.timestamp.wall_time;inspector.innerHTML='<h2>Evidence Inspector</h2><pre>'+escapeHtml(JSON.stringify(item.inspection,null,2))+'</pre><h2>Runtime Health</h2><div id="health"></div>';renderHealth();}};track.appendChild(button)}}timeline.appendChild(row)}}
function escapeHtml(value){{return value.replace(/[&<>\"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#039;'}}[c]))}}
function renderHealth(){{const root=document.querySelector('#health');for(const [name,state] of Object.entries(DATA.health)){{const row=document.createElement('div');row.className='health';row.innerHTML=`<span>${{escapeHtml(name)}}</span><span>${{state.status}}</span>`;root.appendChild(row)}}}}
renderHealth();</script></body></html>"""
