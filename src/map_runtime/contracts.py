"""Stable data contracts shared by MAP components."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum, StrEnum
from typing import Any, Mapping
from uuid import uuid4


JsonValue = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]


def _require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


def _json_compatible(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {key: _json_compatible(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_compatible(item) for item in value]
    return value


class ComponentRole(StrEnum):
    SOURCE = "source"
    PERCEPTION = "perception"
    ATTENTION = "attention"
    MEMORY = "memory"
    REASONING = "reasoning"
    CONSUMER = "consumer"
    MEDIA_STORE = "media_store"


class ComponentStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    BUSY = "busy"


class Capability(StrEnum):
    OBSERVE_CAMERA = "observe.camera"
    OBSERVE_MICROPHONE = "observe.microphone"
    OBSERVE_SCREEN = "observe.screen"
    OBSERVE_TERMINAL = "observe.terminal"
    OBSERVE_SERIAL = "observe.serial"
    OBSERVE_USB = "observe.usb"
    WRITE_LOCAL_MEDIA = "write.local_media"
    NETWORK_OUTBOUND = "network.outbound"
    EXECUTE_SHELL = "execute.shell"


@dataclass(frozen=True, slots=True)
class Confidence:
    value: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.value <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")


@dataclass(frozen=True, slots=True)
class TimelinePoint:
    """A wall-clock timestamp paired with a host monotonic reading."""

    wall_time: datetime
    monotonic_ns: int
    clock_id: str = "map.host"

    def __post_init__(self) -> None:
        _require_aware(self.wall_time, "wall_time")
        if self.monotonic_ns < 0:
            raise ValueError("monotonic_ns cannot be negative")
        if not self.clock_id:
            raise ValueError("clock_id is required")


@dataclass(frozen=True, slots=True)
class TimeRange:
    start: TimelinePoint
    end: TimelinePoint

    def __post_init__(self) -> None:
        if self.start.clock_id != self.end.clock_id:
            raise ValueError("time range points must share a clock_id")
        if self.end.monotonic_ns < self.start.monotonic_ns:
            raise ValueError("time range end must not precede start")


@dataclass(frozen=True, slots=True)
class RegionOfInterest:
    """Normalized [0, 1] rectangle so ROIs survive resolution changes."""

    x: float
    y: float
    width: float
    height: float
    label: str | None = None

    def __post_init__(self) -> None:
        values = (self.x, self.y, self.width, self.height)
        if any(value < 0.0 or value > 1.0 for value in values):
            raise ValueError("ROI values must be normalized between 0.0 and 1.0")
        if self.width == 0.0 or self.height == 0.0:
            raise ValueError("ROI width and height must be non-zero")
        if self.x + self.width > 1.0 or self.y + self.height > 1.0:
            raise ValueError("ROI must fit within normalized frame bounds")


@dataclass(frozen=True, slots=True)
class MediaReference:
    """Reference to raw evidence; raw bytes never belong in an event payload."""

    uri: str
    media_type: str
    time_range: TimeRange | None = None
    sha256: str | None = None

    def __post_init__(self) -> None:
        if not self.uri:
            raise ValueError("media URI is required")
        if not self.media_type:
            raise ValueError("media type is required")


@dataclass(frozen=True, slots=True)
class EvidenceReference:
    kind: str
    reference: str
    time_range: TimeRange | None = None
    media: MediaReference | None = None
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.kind or not self.reference:
            raise ValueError("evidence kind and reference are required")
        object.__setattr__(self, "metadata", dict(self.metadata))


@dataclass(frozen=True, slots=True)
class Observation:
    id: str
    session_id: str
    source: str
    type: str
    timestamp: TimelinePoint
    confidence: Confidence
    payload: Mapping[str, JsonValue] = field(default_factory=dict)
    evidence: tuple[EvidenceReference, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", dict(self.payload))


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    """Universal normalized envelope transported by the MAP event bus."""

    id: str
    timestamp: TimelinePoint
    source: str
    type: str
    confidence: Confidence
    payload: Mapping[str, JsonValue]
    evidence: tuple[EvidenceReference, ...]
    session_id: str
    schema_version: int = 1
    correlation_id: str | None = None
    causation_id: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("id", self.id),
            ("source", self.source),
            ("type", self.type),
            ("session_id", self.session_id),
        ):
            if not value:
                raise ValueError(f"{name} is required")
        if self.schema_version < 1:
            raise ValueError("schema_version must be positive")
        object.__setattr__(self, "payload", dict(self.payload))
        object.__setattr__(self, "evidence", tuple(self.evidence))

    @classmethod
    def new(
        cls,
        *,
        timestamp: TimelinePoint,
        source: str,
        type: str,
        session_id: str,
        payload: Mapping[str, JsonValue] | None = None,
        confidence: float = 1.0,
        evidence: tuple[EvidenceReference, ...] = (),
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> "EventEnvelope":
        return cls(
            id=f"evt_{uuid4().hex}",
            timestamp=timestamp,
            source=source,
            type=type,
            confidence=Confidence(confidence),
            payload=payload or {},
            evidence=evidence,
            session_id=session_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )

    def to_dict(self) -> dict[str, Any]:
        data = _json_compatible(asdict(self))
        data["confidence"] = self.confidence.value
        return data


@dataclass(frozen=True, slots=True)
class Episode:
    id: str
    session_id: str
    time_range: TimeRange
    event_ids: tuple[str, ...]
    summary: str | None = None


@dataclass(frozen=True, slots=True)
class PluginManifest:
    name: str
    version: str
    roles: frozenset[ComponentRole]
    capabilities: frozenset[Capability] = frozenset()
    description: str = ""

    def __post_init__(self) -> None:
        if not self.name or not self.version:
            raise ValueError("plugin name and version are required")
        if not self.roles:
            raise ValueError("plugin must declare at least one role")
