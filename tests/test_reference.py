from datetime import UTC, datetime, timedelta

import pytest

from map_runtime.contracts import EventEnvelope, RegionOfInterest, TimelinePoint
from map_runtime.reference import (
    FirmwareFlashStateMachine,
    HardwareSceneRois,
    PhysicalHardwareObserver,
    ResetState,
    XiaoResetStateMachine,
)


def events(types_and_payloads):
    origin = datetime(2026, 9, 16, tzinfo=UTC)
    return tuple(
        EventEnvelope.new(
            timestamp=TimelinePoint(origin + timedelta(seconds=index), index, "clock"),
            source="test",
            type=event_type,
            session_id="session",
            payload=payload,
        )
        for index, (event_type, payload) in enumerate(types_and_payloads, start=1)
    )


def test_real_xiao_disconnect_sequence_reaches_ready_with_provenance() -> None:
    sequence = events(
        (
            ("map.serial.disconnected", {}),
            ("map.usb.disconnected", {}),
            ("map.serial.reconnected", {}),
            ("map.usb.connected", {}),
            ("map.serial.message", {"text": "Wi-Fi connected. XIAO IP: 192.168.12.101"}),
        )
    )
    machine = XiaoResetStateMachine()
    derived = tuple(item for event in sequence for item in machine.process(event))
    assert machine.state == ResetState.READY
    assert derived[-1].event_type == "map.device.reset"
    assert derived[-1].payload["observation_event_ids"] == [item.event_id for item in sequence]
    assert len(derived[-1].evidence_refs) == len(sequence)


def test_firmware_flash_state_machine_tracks_full_recovery() -> None:
    sequence = events(
        (
            ("map.firmware.flash.started", {}),
            ("map.firmware.flash.progress", {"percent": 50}),
            ("map.firmware.flash.command.completed", {}),
            ("map.usb.disconnected", {}),
            ("map.usb.connected", {}),
            ("map.serial.reconnected", {}),
            ("map.serial.message", {"text": "ready"}),
        )
    )
    machine = FirmwareFlashStateMachine()
    derived = tuple(result for event in sequence if (result := machine.process(event)))
    assert derived[-1].event_type == "map.firmware.flash.completed"
    assert derived[-1].metadata["promote"] is True
    assert len(derived[-1].evidence_refs) == len(sequence)


def test_physical_observer_reports_board_led_and_interaction() -> None:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    previous = np.zeros((100, 100, 3), dtype=np.uint8)
    current = previous.copy()
    cv2.rectangle(current, (10, 10), (60, 60), (255, 255, 255), 2)
    current[20:30, 20:30, 2] = 255
    current[60:90, 60:90] = 180
    frame = events((("map.camera.frame", {}),))[0]
    observer = PhysicalHardwareObserver(
        HardwareSceneRois(
            board=RegionOfInterest(0.0, 0.0, 0.7, 0.7),
            led=RegionOfInterest(0.15, 0.15, 0.2, 0.2),
            interaction=RegionOfInterest(0.5, 0.5, 0.5, 0.5),
        )
    )
    observation = observer.observe(previous, current, frame_event=frame)
    assert observation.payload["board_present"] is True
    assert observation.payload["led_state"] == "on"
    assert observation.payload["hand_interaction"] is True
    assert observation.evidence_refs[0].reference == frame.event_id
