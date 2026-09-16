import struct
from datetime import UTC, datetime

import pytest

from map_runtime.attention import (
    AttentionDebtQueue,
    ComputeGovernor,
    ComputeInputs,
    SamplingMode,
)
from map_runtime.contracts import EventEnvelope, RegionOfInterest, TimelinePoint
from map_runtime.perception import (
    MarkerTracker,
    OpenCvChangeDetector,
    RoiPolicy,
    VoiceActivityDetector,
)


def _event(*, ns: int) -> EventEnvelope:
    return EventEnvelope.new(
        timestamp=TimelinePoint(datetime(2026, 9, 16, tzinfo=UTC), ns, "test"),
        source="test",
        type="observed",
        session_id="session",
    )


def test_change_detector_reports_global_and_roi_change() -> None:
    np = pytest.importorskip("numpy")
    previous = np.zeros((100, 100, 3), dtype=np.uint8)
    current = previous.copy()
    current[10:30, 10:30] = 255
    detector = OpenCvChangeDetector(pixel_threshold=20, motion_fraction=0.03)
    metrics = detector.compare(
        previous,
        current,
        rois={"work": RegionOfInterest(0.0, 0.0, 0.5, 0.5)},
    )
    assert metrics.motion_detected
    assert metrics.changed_fraction == pytest.approx(0.04)
    assert metrics.regional_changes["work"] == pytest.approx(0.16)


def test_roi_policy_validates_sampling_and_threshold() -> None:
    roi = RegionOfInterest(0, 0, 1, 1)
    assert RoiPolicy(roi, sample_hz=2, change_threshold=0.1, priority=2).priority == 2
    with pytest.raises(ValueError, match="sample_hz"):
        RoiPolicy(roi, sample_hz=0, change_threshold=0.1)


@pytest.mark.parametrize(
    ("inputs", "expected"),
    [
        (ComputeInputs(0.96, 0.1, 0.1, 1.0, 1.0), SamplingMode.PAUSED),
        (ComputeInputs(0.1, 0.85, 0.1, 0.5, 0.5), SamplingMode.LOW),
        (ComputeInputs(0.2, 0.2, 0.2, 0.8, 0.7), SamplingMode.BURST),
        (ComputeInputs(0.2, 0.2, 0.2, 0.1, 0.05), SamplingMode.LOW),
        (ComputeInputs(0.2, 0.2, 0.2, 0.4, 0.4), SamplingMode.NORMAL),
    ],
)
def test_compute_governor_policy(inputs: ComputeInputs, expected: SamplingMode) -> None:
    assert ComputeGovernor().decide(inputs).mode == expected


def test_attention_debt_queue_preserves_priority_and_review_state() -> None:
    queue = AttentionDebtQueue()
    low, high = _event(ns=1), _event(ns=2)
    queue.defer(low, priority=1)
    queue.defer(high, priority=10)
    reviewed = queue.next()
    assert reviewed is not None
    assert reviewed.event_id == high.event_id
    assert reviewed.metadata["attention_status"] == "IN_REVIEW"
    assert len(queue) == 1


def test_vad_gates_quiet_and_active_pcm16() -> None:
    detector = VoiceActivityDetector(rms_threshold=500)
    quiet = struct.pack("<100h", *([10] * 100))
    active = struct.pack("<100h", *([1000] * 100))
    assert detector.analyze_pcm16(quiet)[0] is False
    assert detector.analyze_pcm16(active)[0] is True


@pytest.mark.parametrize(
    ("family", "dictionary_name"),
    [
        ("aruco_4x4_50", "DICT_4X4_50"),
        ("apriltag_36h11", "DICT_APRILTAG_36h11"),
    ],
)
def test_marker_tracker_detects_supported_landmarks(family: str, dictionary_name: str) -> None:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary_name))
    marker = cv2.aruco.generateImageMarker(dictionary, 7, 120)
    frame = np.full((180, 180), 255, dtype=np.uint8)
    frame[30:150, 30:150] = marker
    detected = MarkerTracker().detect(frame, family=family)
    assert detected[0].marker_id == 7
