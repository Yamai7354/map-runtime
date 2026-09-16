"""Cheap local perception primitives used before model inference."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, ClassVar

from map_runtime.contracts import RegionOfInterest


@dataclass(frozen=True, slots=True)
class ChangeMetrics:
    mean_difference: float
    brightness_change: float
    changed_fraction: float
    motion_detected: bool
    regional_changes: dict[str, float] = field(default_factory=dict)


class OpenCvChangeDetector:
    def __init__(self, *, pixel_threshold: int = 20, motion_fraction: float = 0.02) -> None:
        if not 0 <= pixel_threshold <= 255:
            raise ValueError("pixel_threshold must be between 0 and 255")
        if not 0.0 <= motion_fraction <= 1.0:
            raise ValueError("motion_fraction must be between 0 and 1")
        self.pixel_threshold = pixel_threshold
        self.motion_fraction = motion_fraction

    def compare(
        self,
        previous: Any,
        current: Any,
        *,
        rois: dict[str, RegionOfInterest] | None = None,
    ) -> ChangeMetrics:
        import cv2
        import numpy as np

        if previous.shape[:2] != current.shape[:2]:
            raise ValueError("frames must have the same dimensions")
        prior_gray = self._gray(previous, cv2)
        current_gray = self._gray(current, cv2)
        difference = cv2.absdiff(prior_gray, current_gray)
        changed = difference >= self.pixel_threshold
        changed_fraction = float(np.count_nonzero(changed) / changed.size)
        regional = {name: self._region_fraction(changed, roi) for name, roi in (rois or {}).items()}
        return ChangeMetrics(
            mean_difference=float(np.mean(difference) / 255.0),
            brightness_change=float(abs(np.mean(current_gray) - np.mean(prior_gray)) / 255.0),
            changed_fraction=changed_fraction,
            motion_detected=changed_fraction >= self.motion_fraction,
            regional_changes=regional,
        )

    @staticmethod
    def _gray(frame: Any, cv2: Any) -> Any:
        return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame

    @staticmethod
    def _region_fraction(changed: Any, roi: RegionOfInterest) -> float:
        import numpy as np

        height, width = changed.shape[:2]
        x1, y1 = int(roi.x * width), int(roi.y * height)
        x2, y2 = int((roi.x + roi.width) * width), int((roi.y + roi.height) * height)
        region = changed[y1:y2, x1:x2]
        return float(np.count_nonzero(region) / region.size) if region.size else 0.0


@dataclass(frozen=True, slots=True)
class RoiPolicy:
    roi: RegionOfInterest
    sample_hz: float
    change_threshold: float
    priority: int = 0

    def __post_init__(self) -> None:
        if self.sample_hz <= 0:
            raise ValueError("sample_hz must be positive")
        if not 0.0 <= self.change_threshold <= 1.0:
            raise ValueError("change_threshold must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class Marker:
    marker_id: int
    family: str
    corners: tuple[tuple[float, float], ...]


class MarkerTracker:
    _FAMILIES: ClassVar[dict[str, str]] = {
        "aruco_4x4_50": "DICT_4X4_50",
        "apriltag_36h11": "DICT_APRILTAG_36h11",
    }

    def detect(self, frame: Any, *, family: str = "aruco_4x4_50") -> tuple[Marker, ...]:
        import cv2

        if family not in self._FAMILIES:
            raise ValueError(f"unsupported marker family: {family}")
        if not hasattr(cv2, "aruco"):
            raise RuntimeError("marker tracking requires opencv-contrib-python")
        dictionary_id = getattr(cv2.aruco, self._FAMILIES[family])
        dictionary = cv2.aruco.getPredefinedDictionary(dictionary_id)
        detector = cv2.aruco.ArucoDetector(dictionary)
        corners, ids, _ = detector.detectMarkers(frame)
        if ids is None:
            return ()
        return tuple(
            Marker(
                int(marker_id[0]),
                family,
                tuple((float(x), float(y)) for x, y in marker_corners[0]),
            )
            for marker_corners, marker_id in zip(corners, ids, strict=True)
        )


class VoiceActivityDetector:
    def __init__(self, *, rms_threshold: float = 500.0) -> None:
        if rms_threshold < 0:
            raise ValueError("rms_threshold cannot be negative")
        self.rms_threshold = rms_threshold

    def analyze_pcm16(self, content: bytes) -> tuple[bool, float]:
        if len(content) % 2:
            raise ValueError("PCM16 content must contain complete samples")
        if not content:
            return False, 0.0
        samples = memoryview(content).cast("h")
        rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
        return rms >= self.rms_threshold, rms
