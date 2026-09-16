"""SQLite operational event ledger. It is intentionally not semantic memory."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Self

from map_runtime.contracts import ComponentRole, EventEnvelope, PluginManifest


class EventStoreUnavailableError(RuntimeError):
    pass


class EventStoreCorruptionError(RuntimeError):
    pass


class SQLiteEventStore:
    manifest = PluginManifest(
        name="map.sqlite-event-store",
        version="0.1.0",
        roles=frozenset({ComponentRole.EVENT_STORE}),
    )

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._db = sqlite3.connect(path)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    wall_time TEXT NOT NULL,
                    monotonic_ns INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    correlation_id TEXT,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    preserved INTEGER NOT NULL DEFAULT 0,
                    event_json TEXT NOT NULL
                )
                """
            )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_query ON events(session_id, monotonic_ns, event_type, source_id)"
            )
            self._db.commit()
        except sqlite3.Error as exc:
            raise EventStoreUnavailableError(
                f"cannot open SQLite event store {path}: {type(exc).__name__}: {exc}"
            ) from exc

    async def append(self, event: EventEnvelope) -> None:
        self._db.execute(
            """INSERT OR REPLACE INTO events
            (event_id, session_id, wall_time, monotonic_ns, event_type, source_id,
             confidence, correlation_id, event_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event.event_id,
                event.session_id,
                event.timestamp.wall_time.astimezone(UTC).isoformat(),
                event.timestamp.monotonic_ns,
                event.event_type,
                event.source_id,
                event.confidence.value,
                event.correlation_id,
                json.dumps(event.to_dict(), separators=(",", ":")),
            ),
        )
        self._db.commit()

    async def query(
        self,
        *,
        session_id: str | None = None,
        start_ns: int | None = None,
        end_ns: int | None = None,
        event_type: str | None = None,
        source_id: str | None = None,
        min_confidence: float | None = None,
        correlation_id: str | None = None,
    ) -> tuple[EventEnvelope, ...]:
        conditions: list[str] = []
        values: list[Any] = []
        for column, value in (
            ("session_id", session_id),
            ("event_type", event_type),
            ("source_id", source_id),
            ("correlation_id", correlation_id),
        ):
            if value is not None:
                conditions.append(f"{column} = ?")
                values.append(value)
        if start_ns is not None:
            conditions.append("monotonic_ns >= ?")
            values.append(start_ns)
        if end_ns is not None:
            conditions.append("monotonic_ns <= ?")
            values.append(end_ns)
        if min_confidence is not None:
            conditions.append("confidence >= ?")
            values.append(min_confidence)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self._db.execute(
            f"SELECT event_json FROM events{where} ORDER BY monotonic_ns, event_id", values
        ).fetchall()
        events = []
        for row in rows:
            try:
                events.append(EventEnvelope.from_dict(json.loads(row[0])))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                raise EventStoreCorruptionError(
                    f"invalid event record in {self.path}: {type(exc).__name__}: {exc}"
                ) from exc
        return tuple(events)

    def preserve(self, event_id: str, *, pinned: bool = False) -> None:
        self._db.execute(
            "UPDATE events SET preserved = 1, pinned = MAX(pinned, ?) WHERE event_id = ?",
            (int(pinned), event_id),
        )
        self._db.commit()

    def apply_retention(
        self,
        *,
        keep_days: int | None = None,
        session_id: str | None = None,
        max_bytes: int | None = None,
    ) -> int:
        conditions = ["pinned = 0", "preserved = 0"]
        values: list[Any] = []
        if keep_days is not None:
            cutoff = datetime.now(UTC) - timedelta(days=keep_days)
            conditions.append("wall_time < ?")
            values.append(cutoff.isoformat())
        if session_id is not None:
            conditions.append("session_id = ?")
            values.append(session_id)
        removed = 0
        if keep_days is not None or session_id is not None:
            cursor = self._db.execute(
                f"DELETE FROM events WHERE {' AND '.join(conditions)}", values
            )
            removed += cursor.rowcount
        self._db.commit()
        if max_bytes is not None:
            removed += self._shrink_to(max_bytes)
        return removed

    def _shrink_to(self, max_bytes: int) -> int:
        removed = 0
        while self.path.exists() and self.path.stat().st_size > max_bytes:
            row = self._db.execute(
                "SELECT event_id FROM events WHERE pinned = 0 AND preserved = 0 ORDER BY monotonic_ns LIMIT 1"
            ).fetchone()
            if row is None:
                break
            self._db.execute("DELETE FROM events WHERE event_id = ?", row)
            self._db.commit()
            removed += 1
        return removed

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
