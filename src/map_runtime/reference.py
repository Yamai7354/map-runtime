"""ReSpeaker/XIAO reference state machines and physical observations."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from map_runtime.contracts import EventEnvelope, EvidenceReference, RegionOfInterest
from map_runtime.perception import OpenCvChangeDetector


class ResetState(StrEnum):
    READY = "ready"
    USB_LOST = "usb_lost"
    USB_RETURNED = "usb_returned"
    SERIAL_BOOT = "serial_boot"


@dataclass(slots=True)
class XiaoResetStateMachine:
    state: ResetState = ResetState.READY
    _contributors: list[EventEnvelope] = field(default_factory=list, init=False, repr=False)

    _LOST = frozenset({"map.usb.disconnected", "map.serial.disconnected"})
    _RETURNED = frozenset({"map.usb.connected", "map.serial.reconnected"})
    _BOOT_MARKERS = ("boot", "rst:", "esp-rom", "starting", "firmware")
    _READY_MARKERS = ("wi-fi connected", "wifi=ok", "ready", "xiao ip:")

    def process(self, event: EventEnvelope) -> tuple[EventEnvelope, ...]:
        if self.state == ResetState.READY:
            if event.event_type not in self._LOST:
                return ()
            self._contributors = [event]
            return (self._transition(event, ResetState.USB_LOST),)

        if event.event_type in self._LOST:
            self._contributors.append(event)
            return ()

        if self.state == ResetState.USB_LOST and event.event_type in self._RETURNED:
            self._contributors.append(event)
            return (self._transition(event, ResetState.USB_RETURNED),)

        if self.state == ResetState.USB_RETURNED and event.event_type in self._RETURNED:
            self._contributors.append(event)
            return ()

        if event.event_type != "map.serial.message":
            return ()
        text = str(event.payload.get("text", "")).lower()
        if self.state == ResetState.USB_RETURNED and any(
            marker in text for marker in self._BOOT_MARKERS
        ):
            self._contributors.append(event)
            return (self._transition(event, ResetState.SERIAL_BOOT),)
        if self.state in (ResetState.USB_RETURNED, ResetState.SERIAL_BOOT) and any(
            marker in text for marker in self._READY_MARKERS
        ):
            self._contributors.append(event)
            transitions: list[EventEnvelope] = []
            if self.state == ResetState.USB_RETURNED:
                transitions.append(self._transition(event, ResetState.SERIAL_BOOT))
            transitions.append(self._completed(event))
            self.state = ResetState.READY
            self._contributors = []
            return tuple(transitions)
        return ()

    def _transition(self, trigger: EventEnvelope, next_state: ResetState) -> EventEnvelope:
        previous = self.state
        self.state = next_state
        return EventEnvelope.new(
            timestamp=trigger.timestamp,
            source="map.reference.xiao-reset",
            type="map.reference.reset.transition",
            session_id=trigger.session_id,
            confidence=trigger.confidence.value,
            evidence=self._evidence(),
            causation_id=trigger.event_id,
            payload={"previous_state": previous.value, "state": next_state.value},
            metadata={"record_kind": "interpretation", "model": "xiao-reset-v1"},
        )

    def _completed(self, trigger: EventEnvelope) -> EventEnvelope:
        return EventEnvelope.new(
            timestamp=trigger.timestamp,
            source="map.reference.xiao-reset",
            type="map.device.reset",
            session_id=trigger.session_id,
            confidence=min(item.confidence.value for item in self._contributors),
            evidence=self._evidence(),
            causation_id=trigger.event_id,
            payload={
                "subject": "XIAO",
                "subject_type": "EmbeddedDevice",
                "summary": "device disconnected, returned, booted, and became ready",
                "observation_event_ids": [item.event_id for item in self._contributors],
                "state": ResetState.READY.value,
            },
            metadata={
                "record_kind": "interpretation",
                "model": "xiao-reset-state-machine",
                "model_version": "1",
                "promote": True,
            },
        )

    def _evidence(self) -> tuple[EvidenceReference, ...]:
        return tuple(
            EvidenceReference("event", item.event_id, metadata={"event_type": item.event_type})
            for item in self._contributors
        )


class FlashState(StrEnum):
    IDLE = "idle"
    FLASHING = "flashing"
    FLASH_COMPLETE = "flash_complete"
    RESET = "reset"
    USB_RETURNED = "usb_returned"
    SERIAL_BOOT = "serial_boot"
    READY = "ready"


@dataclass(slots=True)
class FirmwareFlashStateMachine:
    state: FlashState = FlashState.IDLE
    _contributors: list[EventEnvelope] = field(default_factory=list, init=False, repr=False)

    def process(self, event: EventEnvelope) -> EventEnvelope | None:
        transitions = {
            (FlashState.IDLE, "map.firmware.flash.started"): FlashState.FLASHING,
            (FlashState.FLASHING, "map.firmware.flash.command.completed"): FlashState.FLASH_COMPLETE,
            (FlashState.FLASH_COMPLETE, "map.usb.disconnected"): FlashState.RESET,
            (FlashState.RESET, "map.usb.connected"): FlashState.USB_RETURNED,
            (FlashState.USB_RETURNED, "map.serial.reconnected"): FlashState.SERIAL_BOOT,
        }
        if self.state == FlashState.FLASHING and event.event_type == "map.firmware.flash.progress":
            self._contributors.append(event)
            return self._event(event, self.state, completed=False)
        next_state = transitions.get((self.state, event.event_type))
        if next_state is not None:
            if self.state == FlashState.IDLE:
                self._contributors = []
            self._contributors.append(event)
            self.state = next_state
            return self._event(event, next_state, completed=False)
        if self.state in (FlashState.USB_RETURNED, FlashState.SERIAL_BOOT):
            text = str(event.payload.get("text", "")).lower()
            if event.event_type == "map.serial.message" and any(
                marker in text for marker in ("ready", "wi-fi connected", "wifi=ok", "xiao ip:")
            ):
                self._contributors.append(event)
                self.state = FlashState.READY
                result = self._event(event, FlashState.READY, completed=True)
                self.state = FlashState.IDLE
                self._contributors = []
                return result
        return None

    def _event(
        self, trigger: EventEnvelope, state: FlashState, *, completed: bool
    ) -> EventEnvelope:
        return EventEnvelope.new(
            timestamp=trigger.timestamp,
            source="map.reference.firmware-flash",
            type=("map.firmware.flash.completed" if completed else "map.reference.flash.transition"),
            session_id=trigger.session_id,
            evidence=tuple(EvidenceReference("event", item.event_id) for item in self._contributors),
            causation_id=trigger.event_id,
            payload={
                "subject": "XIAO",
                "state": state.value,
                "observation_event_ids": [item.event_id for item in self._contributors],
            },
            metadata={
                "record_kind": "interpretation",
                "model": "firmware-flash-state-machine",
                "model_version": "1",
                "promote": completed,
            },
        )


@dataclass(frozen=True, slots=True)
class HardwareSceneRois:
    board: RegionOfInterest
    led: RegionOfInterest
    interaction: RegionOfInterest


class PhysicalHardwareObserver:
    """Conservative ROI heuristics for the Rocketfish reference view."""

    def __init__(self, rois: HardwareSceneRois, *, motion_fraction: float = 0.03) -> None:
        self.rois = rois
        self.detector = OpenCvChangeDetector(motion_fraction=motion_fraction)

    def observe(
        self, previous: Any, current: Any, *, frame_event: EventEnvelope
    ) -> EventEnvelope:
        import cv2
        import numpy as np

        roi_map = {
            "board": self.rois.board,
            "led": self.rois.led,
            "interaction": self.rois.interaction,
        }
        metrics = self.detector.compare(previous, current, rois=roi_map)
        board = self._crop(current, self.rois.board)
        led = self._crop(current, self.rois.led)
        gray = cv2.cvtColor(board, cv2.COLOR_BGR2GRAY)
        edge_density = float(np.count_nonzero(cv2.Canny(gray, 50, 150)) / gray.size)
        mean_bgr = np.mean(led, axis=(0, 1))
        led_brightness = float(np.max(mean_bgr) / 255.0)
        led_color = ("blue", "green", "red")[int(np.argmax(mean_bgr))]
        board_present = edge_density >= 0.02
        hand_interaction = metrics.regional_changes["interaction"] >= 0.03
        hardware_movement = metrics.regional_changes["board"] >= 0.03
        confidence = min(1.0, max(0.2, edge_density * 5.0 + 0.4))
        return EventEnvelope.new(
            timestamp=frame_event.timestamp,
            source="map.perception.hardware-scene",
            type="map.hardware.observation",
            session_id=frame_event.session_id,
            confidence=confidence,
            evidence=(
                EvidenceReference(
                    "event", frame_event.event_id, metadata={"event_type": frame_event.event_type}
                ),
                *frame_event.evidence_refs,
            ),
            causation_id=frame_event.event_id,
            payload={
                "board_present": board_present,
                "led_state": "on" if led_brightness >= 0.25 else "off",
                "led_color": led_color,
                "led_brightness": led_brightness,
                "hand_interaction": hand_interaction,
                "hardware_movement": hardware_movement,
                "usb_connection_area_change": metrics.regional_changes["interaction"],
                "board_edge_density": edge_density,
            },
            metadata={"record_kind": "observation", "model": "opencv-roi-heuristics-v1"},
        )

    @staticmethod
    def _crop(frame: Any, roi: RegionOfInterest) -> Any:
        height, width = frame.shape[:2]
        x1, y1 = int(roi.x * width), int(roi.y * height)
        x2, y2 = int((roi.x + roi.width) * width), int((roi.y + roi.height) * height)
        return frame[y1:y2, x1:x2]
