"""Filesystem-backed local media/evidence storage."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from map_runtime.contracts import (
    ComponentRole,
    MediaReference,
    PluginManifest,
    TimelinePoint,
    TimeRange,
)


class FilesystemMediaStore:
    manifest = PluginManifest(
        name="map.filesystem-media-store",
        version="0.1.0",
        roles=frozenset({ComponentRole.MEDIA_STORE}),
    )

    def __init__(self, root: Path, *, min_free_bytes: int = 0) -> None:
        if min_free_bytes < 0:
            raise ValueError("min_free_bytes cannot be negative")
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._index = self.root / "media-index.jsonl"
        self.min_free_bytes = min_free_bytes

    async def put(
        self, content: bytes, *, media_type: str, time_range: TimeRange
    ) -> MediaReference:
        free = shutil.disk_usage(self.root).free
        required = self.min_free_bytes + len(content)
        if free < required:
            raise OSError(
                f"media store disk pressure: {free} bytes free, {required} bytes required"
            )
        digest = hashlib.sha256(content).hexdigest()
        suffix = _suffix_for(media_type)
        target = self.root / digest[:2] / f"{digest}{suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            temporary = target.with_name(f".{uuid4().hex}.tmp")
            temporary.write_bytes(content)
            temporary.replace(target)
        reference = MediaReference(target.as_uri(), media_type, time_range, digest)
        record = {
            "uri": reference.uri,
            "media_type": media_type,
            "sha256": digest,
            "start_ns": time_range.start.monotonic_ns,
            "end_ns": time_range.end.monotonic_ns,
            "start_wall": time_range.start.wall_time.isoformat(),
            "end_wall": time_range.end.wall_time.isoformat(),
            "clock_id": time_range.start.clock_id,
        }
        with self._index.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        return reference

    async def read(self, reference: MediaReference) -> bytes:
        path = _local_path(reference.uri)
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError("media reference escapes configured store root")
        content = resolved.read_bytes()
        if reference.sha256 and hashlib.sha256(content).hexdigest() != reference.sha256:
            raise OSError("media checksum mismatch")
        return content

    def query(self, start_ns: int, end_ns: int) -> tuple[MediaReference, ...]:
        if not self._index.exists():
            return ()
        results: list[MediaReference] = []
        for line in self._index.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["end_ns"] < start_ns or record["start_ns"] > end_ns:
                continue
            time_range = TimeRange(
                TimelinePoint(
                    datetime.fromisoformat(record["start_wall"]),
                    record["start_ns"],
                    record["clock_id"],
                ),
                TimelinePoint(
                    datetime.fromisoformat(record["end_wall"]),
                    record["end_ns"],
                    record["clock_id"],
                ),
            )
            results.append(
                MediaReference(record["uri"], record["media_type"], time_range, record["sha256"])
            )
        return tuple(results)


def _suffix_for(media_type: str) -> str:
    return {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "audio/wav": ".wav",
        "video/mp4": ".mp4",
    }.get(media_type, ".bin")


def _local_path(uri: str) -> Path:
    from urllib.parse import unquote, urlparse

    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise ValueError("filesystem media store accepts only file URIs")
    path = unquote(parsed.path)
    if parsed.netloc:
        path = f"//{parsed.netloc}{path}"
    if len(path) >= 3 and path[0] == "/" and path[2] == ":":
        path = path[1:]
    return Path(path)
