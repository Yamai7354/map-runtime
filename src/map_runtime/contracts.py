"""Stable data contracts shared by MAP components."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import Enum, StrEnum
from typing import Any, cast
from uuid import uuid4

JsonValue = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]


def _require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


def _json_compatible(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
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
    EVENT_STORE = "event_store"
    KNOWLEDGE = "knowledge"
    OUTPUT = "output"
    SPEECH_SYNTHESIS = "speech_synthesis"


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
class ObservationReference:
    observation_id: str
    source_id: str
    timestamp: TimelinePoint

    def __post_init__(self) -> None:
        if not self.observation_id or not self.source_id:
            raise ValueError("observation_id and source_id are required")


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

    event_id: str
    timestamp: TimelinePoint
    source_id: str
    event_type: str
    confidence: Confidence
    payload: Mapping[str, JsonValue]
    evidence_refs: tuple[EvidenceReference, ...]
    session_id: str
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)
    schema_version: int = 1
    correlation_id: str | None = None
    causation_id: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("event_id", self.event_id),
            ("source_id", self.source_id),
            ("event_type", self.event_type),
            ("session_id", self.session_id),
        ):
            if not value:
                raise ValueError(f"{name} is required")
        if self.schema_version < 1:
            raise ValueError("schema_version must be positive")
        object.__setattr__(self, "payload", dict(self.payload))
        object.__setattr__(self, "evidence_refs", tuple(self.evidence_refs))
        object.__setattr__(self, "metadata", dict(self.metadata))

    # Compatibility aliases for the original M0 vocabulary. New code should use
    # the explicit envelope names above.
    @property
    def id(self) -> str:
        return self.event_id

    @property
    def source(self) -> str:
        return self.source_id

    @property
    def type(self) -> str:
        return self.event_type

    @property
    def evidence(self) -> tuple[EvidenceReference, ...]:
        return self.evidence_refs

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
        metadata: Mapping[str, JsonValue] | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> EventEnvelope:
        return cls(
            event_id=f"evt_{uuid4().hex}",
            timestamp=timestamp,
            source_id=source,
            event_type=type,
            confidence=Confidence(confidence),
            payload=payload or {},
            evidence_refs=evidence,
            session_id=session_id,
            metadata=metadata or {},
            correlation_id=correlation_id,
            causation_id=causation_id,
        )

    def to_dict(self) -> dict[str, Any]:
        data = _json_compatible(asdict(self))
        data["confidence"] = self.confidence.value
        return cast(dict[str, Any], data)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EventEnvelope:
        def point(raw: Mapping[str, Any]) -> TimelinePoint:
            return TimelinePoint(
                datetime.fromisoformat(str(raw["wall_time"])),
                int(raw["monotonic_ns"]),
                str(raw.get("clock_id", "map.host")),
            )

        def time_range(raw: Mapping[str, Any] | None) -> TimeRange | None:
            return None if raw is None else TimeRange(point(raw["start"]), point(raw["end"]))

        evidence: list[EvidenceReference] = []
        for raw in data.get("evidence_refs", data.get("evidence", [])):
            media_raw = raw.get("media")
            media = None
            if media_raw:
                media = MediaReference(
                    str(media_raw["uri"]),
                    str(media_raw["media_type"]),
                    time_range(media_raw.get("time_range")),
                    media_raw.get("sha256"),
                )
            evidence.append(
                EvidenceReference(
                    str(raw["kind"]),
                    str(raw["reference"]),
                    time_range(raw.get("time_range")),
                    media,
                    raw.get("metadata", {}),
                )
            )
        return cls(
            event_id=str(data.get("event_id", data.get("id"))),
            timestamp=point(data["timestamp"]),
            source_id=str(data.get("source_id", data.get("source"))),
            event_type=str(data.get("event_type", data.get("type"))),
            payload=data.get("payload", {}),
            confidence=Confidence(float(data["confidence"])),
            evidence_refs=tuple(evidence),
            session_id=str(data["session_id"]),
            metadata=data.get("metadata", {}),
            schema_version=int(data.get("schema_version", 1)),
            correlation_id=data.get("correlation_id"),
            causation_id=data.get("causation_id"),
        )


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    status: ComponentStatus
    message: str = ""
    details: Mapping[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "details", dict(self.details))


@dataclass(frozen=True, slots=True)
class Episode:
    id: str
    session_id: str
    time_range: TimeRange
    event_ids: tuple[str, ...]
    summary: str | None = None


@dataclass(frozen=True, slots=True)
class KnowledgePromotion:
    subject_label: str
    subject_type: str
    relation: str
    object_label: str
    object_type: str
    namespace: str
    confidence: Confidence
    source_event_ids: tuple[str, ...]
    evidence_refs: tuple[EvidenceReference, ...] = ()
    observed_at: datetime | None = None
    model: str | None = None
    model_version: str | None = None
    properties: Mapping[str, JsonValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        required = (
            self.subject_label,
            self.subject_type,
            self.relation,
            self.object_label,
            self.object_type,
            self.namespace,
        )
        if any(not value for value in required):
            raise ValueError("knowledge promotion identity fields are required")
        if not self.source_event_ids:
            raise ValueError("knowledge promotion requires source event IDs")
        object.__setattr__(self, "properties", dict(self.properties))


@dataclass(frozen=True, slots=True)
class KnowledgeRecord:
    record_id: str
    subject: str
    relation: str
    object: str
    confidence: Confidence
    provenance: Mapping[str, JsonValue] = field(default_factory=dict)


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
