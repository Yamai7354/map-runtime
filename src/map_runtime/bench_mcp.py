"""MCP server that lets AI agents look at the electronics bench through MAP's camera.

Agents call tools that return current JPEG frames of the workbench. When the MAP camera
launcher is already capturing, frames come from its ``sessions/live-camera/latest.jpg``
(Windows webcams normally allow only one owner). Otherwise the server opens the camera
itself for the duration of one call and releases it afterwards, so it never holds the
device between requests.

Run with ``map-bench-mcp`` (stdio transport). Settings come from environment variables:

- ``MAP_BENCH_CAMERA_URL``    stream URL (default: Kasa EC60 via go2rtc,
  ``rtsp://127.0.0.1:8754/ec60``); set to an empty string to use a local webcam instead
- ``MAP_BENCH_CAMERA_INDEX``  DirectShow device index when no URL is set (default ``0``)
- ``MAP_BENCH_OUTPUT_DIR``    where captured frames are kept (default ``<repo>/sessions/bench``)
- ``MAP_BENCH_LIVE_DIR``      launcher output folder (default ``<repo>/sessions/live-camera``)
- ``MAP_BENCH_WARMUP_SECONDS`` frames discarded while exposure settles (default ``1.5``)
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_MAX_AGE_SECONDS = 5.0
DEFAULT_CAMERA_URL = "rtsp://127.0.0.1:8754/ec60"  # Kasa EC60 "Spot" camera via go2rtc
GO2RTC_DIR = REPO_ROOT / "go2rtc_win64"
MAX_BURST = 8
DARK_MEAN_THRESHOLD = 12.0


@dataclass(frozen=True, slots=True)
class BenchSettings:
    camera_index: int
    camera_url: str
    output_dir: Path
    live_dir: Path
    warmup_seconds: float

    @classmethod
    def from_env(cls) -> BenchSettings:
        return cls(
            camera_index=int(os.environ.get("MAP_BENCH_CAMERA_INDEX", "0")),
            camera_url=os.environ.get("MAP_BENCH_CAMERA_URL", DEFAULT_CAMERA_URL).strip(),
            output_dir=Path(
                os.environ.get("MAP_BENCH_OUTPUT_DIR", REPO_ROOT / "sessions" / "bench")
            ),
            live_dir=Path(
                os.environ.get("MAP_BENCH_LIVE_DIR", REPO_ROOT / "sessions" / "live-camera")
            ),
            warmup_seconds=float(os.environ.get("MAP_BENCH_WARMUP_SECONDS", "1.5")),
        )


@dataclass(frozen=True, slots=True)
class Frame:
    image: Any  # BGR numpy array
    captured_at: datetime
    origin: str  # "direct" or "live-launcher"


class BenchCamera:
    """Grabs frames on demand, preferring the running MAP launcher's shared frame."""

    def __init__(self, settings: BenchSettings) -> None:
        self.settings = settings
        self._lock = threading.Lock()

    # -- frame sources -------------------------------------------------------------

    def live_state(self) -> dict[str, Any] | None:
        state_path = self.settings.live_dir / "state.json"
        try:
            state: dict[str, Any] = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return state

    def _live_frame(self) -> Frame | None:
        import cv2

        state = self.live_state()
        latest = self.settings.live_dir / "latest.jpg"
        if not state or state.get("status") != "capturing" or not latest.exists():
            return None
        age = time.time() - latest.stat().st_mtime
        if age > LIVE_MAX_AGE_SECONDS:
            return None
        image = cv2.imread(str(latest))
        if image is None:
            return None
        captured = datetime.fromtimestamp(latest.stat().st_mtime, UTC)
        return Frame(image, captured, "live-launcher")

    def _open_capture(self) -> Any:
        import cv2

        url = self.settings.camera_url
        if url:
            ensure_go2rtc(url)
            # Kasa/go2rtc RTSP rejects UDP setup; ask FFmpeg for TCP straight away.
            os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
            capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
            if not capture.isOpened():
                capture.release()
                raise RuntimeError(
                    f"camera stream {url} could not be opened; check that go2rtc is running "
                    "(go2rtc_win64) and that the camera IP in go2rtc.yaml is current"
                )
            return capture
        capture = cv2.VideoCapture(self.settings.camera_index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(self.settings.camera_index)
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(
                f"camera {self.settings.camera_index} could not be opened; another app may "
                "own it (close it, or start 'Start MAP Camera.cmd' so frames are shared)"
            )
        return capture

    def _direct_frames(self, count: int, interval_seconds: float) -> list[Frame]:
        capture = self._open_capture()
        try:
            deadline = time.perf_counter() + self.settings.warmup_seconds
            while time.perf_counter() < deadline:
                capture.read()  # let auto exposure / white balance settle
            frames: list[Frame] = []
            for position in range(count):
                if position:
                    end = time.perf_counter() + interval_seconds
                    while time.perf_counter() < end:
                        capture.read()  # keep draining so the next frame is current
                ok, image = capture.read()
                if not ok or image is None:
                    raise RuntimeError("camera opened but returned no frame")
                frames.append(Frame(image, datetime.now(UTC), "direct"))
            return frames
        finally:
            capture.release()

    def frames(self, count: int = 1, interval_seconds: float = 0.5) -> list[Frame]:
        with self._lock:
            if self.settings.camera_url:
                # Network streams are shared by go2rtc, so always read the camera directly.
                return self._direct_frames(count, interval_seconds)
            if count == 1:
                live = self._live_frame()
                if live is not None:
                    return [live]
            if count > 1 and self._live_frame() is not None:
                frames: list[Frame] = []
                for position in range(count):
                    if position:
                        time.sleep(max(interval_seconds, 1.0))  # launcher saves ~1 frame/s
                    live = self._live_frame()
                    if live is None:
                        break
                    frames.append(live)
                if frames:
                    return frames
            return self._direct_frames(count, interval_seconds)

    # -- persistence ---------------------------------------------------------------

    def save(self, image: Any, captured_at: datetime, label: str) -> Path:
        import cv2

        self.settings.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = captured_at.strftime("%Y%m%dT%H%M%S%fZ")
        path = self.settings.output_dir / f"{label}-{stamp}.jpg"
        cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        latest = self.settings.output_dir / "latest.jpg"
        cv2.imwrite(str(latest), image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        return path


def ensure_go2rtc(url: str) -> None:
    """Start the bundled go2rtc bridge when the URL points at it and it is not running."""
    import socket
    import subprocess

    if not url.startswith("rtsp://127.0.0.1:8754/"):
        return
    with socket.socket() as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", 8754)) == 0:
            return
    exe = GO2RTC_DIR / "go2rtc.exe"
    if not exe.exists():
        raise RuntimeError(f"go2rtc bridge is not running and {exe} was not found")
    subprocess.Popen(
        [str(exe), "-c", "go2rtc.yaml"],
        cwd=GO2RTC_DIR,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", 8754)) == 0:
                return
        time.sleep(0.2)
    raise RuntimeError("started go2rtc but its RTSP port 8754 did not open")


# -- image helpers -------------------------------------------------------------------


def encode_jpeg(image: Any, quality: int = 90) -> bytes:
    import cv2

    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return bytes(encoded.tobytes())


def draw_grid(image: Any, divisions: int = 10) -> Any:
    """Overlay a labelled 0-1 grid so agents can name zoom regions precisely."""
    import cv2

    out = image.copy()
    height, width = out.shape[:2]
    for step in range(1, divisions):
        x = round(width * step / divisions)
        y = round(height * step / divisions)
        cv2.line(out, (x, 0), (x, height - 1), (0, 255, 255), 1)
        cv2.line(out, (0, y), (width - 1, y), (0, 255, 255), 1)
        label = f"{step / divisions:.1f}"
        cv2.putText(out, label, (x + 2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 255), 1)
        cv2.putText(out, label, (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 255), 1)
    return out


def crop_normalized(image: Any, x0: float, y0: float, x1: float, y1: float) -> Any:
    for name, value in (("x0", x0), ("y0", y0), ("x1", x1), ("y1", y1)):
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be between 0 and 1, got {value}")
    if x1 <= x0 or y1 <= y0:
        raise ValueError("x1/y1 must be greater than x0/y0")
    height, width = image.shape[:2]
    left, right = int(x0 * width), max(int(x0 * width) + 1, round(x1 * width))
    top, bottom = int(y0 * height), max(int(y0 * height) + 1, round(y1 * height))
    return image[top:bottom, left:right]


def upscale_to(image: Any, target_long_edge: int) -> Any:
    import cv2

    height, width = image.shape[:2]
    long_edge = max(height, width)
    if long_edge >= target_long_edge:
        return image
    factor = target_long_edge / long_edge
    return cv2.resize(
        image, (round(width * factor), round(height * factor)), interpolation=cv2.INTER_CUBIC
    )


def describe(frame: Frame, path: Path, extra: dict[str, Any] | None = None) -> str:
    height, width = frame.image.shape[:2]
    mean = float(frame.image.mean())
    info: dict[str, Any] = {
        "captured_at": frame.captured_at.isoformat(),
        "source": frame.origin,
        "width": width,
        "height": height,
        "mean_brightness": round(mean, 1),
        "saved_to": str(path),
    }
    if extra:
        info.update(extra)
    if mean < DARK_MEAN_THRESHOLD:
        info["warning"] = (
            "frame is nearly black: the lens may be covered, aimed away, or the bench unlit"
        )
    return json.dumps(info)


# -- MCP server ----------------------------------------------------------------------


def build_server(settings: BenchSettings | None = None) -> Any:
    # Import OpenCV/numpy before the stdio transport starts: on Windows, loading their DLLs
    # while another thread is blocked reading the stdin pipe deadlocks the process.
    import cv2  # noqa: F401
    from mcp.server.fastmcp import FastMCP, Image

    camera = BenchCamera(settings or BenchSettings.from_env())
    server = FastMCP(
        "map-bench-camera",
        instructions=(
            "Live camera pointed at Randy's electronics workbench. Call bench_snapshot to "
            "see the board now (grid=true overlays 0-1 coordinates), then bench_zoom with "
            "those coordinates to inspect parts, LEDs, or wiring. Frames are 1280x720 from a Kasa "
            "camera, so zoomed crops are upscaled and fine silkscreen text may not be legible."
        ),
    )

    @server.tool(structured_output=False)
    def bench_snapshot(grid: bool = False) -> list[Any]:
        """Capture the current view of the electronics bench.

        Set grid=true to overlay a labelled 0-1 coordinate grid, useful for choosing a
        region to pass to bench_zoom.
        """
        frame = camera.frames(1)[0]
        path = camera.save(frame.image, frame.captured_at, "snapshot")
        shown = draw_grid(frame.image) if grid else frame.image
        return [Image(data=encode_jpeg(shown), format="jpeg"), describe(frame, path)]

    @server.tool(structured_output=False)
    def bench_zoom(x0: float, y0: float, x1: float, y1: float) -> list[Any]:
        """Capture a fresh frame and return an enlarged crop of one bench region.

        Coordinates are fractions of the full frame (0,0 = top-left, 1,1 = bottom-right),
        e.g. x0=0.4, y0=0.3, x1=0.7, y1=0.6.
        """
        frame = camera.frames(1)[0]
        crop = crop_normalized(frame.image, x0, y0, x1, y1)
        enlarged = upscale_to(crop, 1024)
        path = camera.save(enlarged, frame.captured_at, "zoom")
        region = {"region": [x0, y0, x1, y1], "crop_pixels": list(crop.shape[1::-1])}
        return [Image(data=encode_jpeg(enlarged), format="jpeg"), describe(frame, path, region)]

    @server.tool(structured_output=False)
    def bench_burst(count: int = 3, interval_seconds: float = 0.5) -> list[Any]:
        """Capture several frames in sequence to see blinking LEDs or changing state.

        count is capped at 8. When the MAP launcher owns the camera, frames are at least
        one second apart because it saves about one frame per second.
        """
        count = max(1, min(int(count), MAX_BURST))
        interval_seconds = max(0.0, min(float(interval_seconds), 10.0))
        results: list[Any] = []
        for position, frame in enumerate(camera.frames(count, interval_seconds)):
            path = camera.save(frame.image, frame.captured_at, f"burst{position}")
            results.append(Image(data=encode_jpeg(frame.image), format="jpeg"))
            results.append(describe(frame, path, {"position": position}))
        return results

    @server.tool()
    def bench_camera_status() -> str:
        """Report which camera is used and whether the MAP launcher is sharing frames."""
        latest = camera.settings.live_dir / "latest.jpg"
        live_age = time.time() - latest.stat().st_mtime if latest.exists() else None
        state = camera.live_state() or {}
        return json.dumps(
            {
                "camera_url": camera.settings.camera_url or None,
                "camera_index": camera.settings.camera_index,
                "launcher_status": state.get("status"),
                "launcher_latest_age_seconds": None if live_age is None else round(live_age, 1),
                "launcher_frames_used": state.get("status") == "capturing"
                and live_age is not None
                and live_age <= LIVE_MAX_AGE_SECONDS,
                "output_dir": str(camera.settings.output_dir),
            }
        )

    return server


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
