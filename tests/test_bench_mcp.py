from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from map_runtime.bench_mcp import (
    BenchCamera,
    BenchSettings,
    crop_normalized,
    draw_grid,
    upscale_to,
)


def _settings(tmp_path: Path) -> BenchSettings:
    return BenchSettings(
        camera_index=99,
        camera_url="",
        output_dir=tmp_path / "bench",
        live_dir=tmp_path / "live",
        warmup_seconds=0.0,
    )


def test_crop_and_upscale_use_normalized_coordinates() -> None:
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    crop = crop_normalized(image, 0.25, 0.5, 0.75, 1.0)
    assert crop.shape[:2] == (240, 320)
    assert upscale_to(crop, 1024).shape[:2] == (768, 1024)
    with pytest.raises(ValueError):
        crop_normalized(image, 0.5, 0.0, 0.4, 1.0)
    with pytest.raises(ValueError):
        crop_normalized(image, -0.1, 0.0, 0.4, 1.0)


def test_grid_does_not_modify_source() -> None:
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    gridded = draw_grid(image)
    assert image.sum() == 0
    assert gridded.sum() > 0


def test_prefers_fresh_launcher_frame(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings.live_dir.mkdir()
    image = np.full((480, 640, 3), 120, dtype=np.uint8)
    cv2.imwrite(str(settings.live_dir / "latest.jpg"), image)
    (settings.live_dir / "state.json").write_text(json.dumps({"status": "capturing"}))

    frames = BenchCamera(settings).frames(1)

    assert frames[0].origin == "live-launcher"
    assert frames[0].image.shape == (480, 640, 3)


def test_stale_launcher_frame_falls_back_to_direct_camera(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings.live_dir.mkdir()
    latest = settings.live_dir / "latest.jpg"
    cv2.imwrite(str(latest), np.zeros((10, 10, 3), dtype=np.uint8))
    old = time.time() - 60
    os.utime(latest, (old, old))
    (settings.live_dir / "state.json").write_text(json.dumps({"status": "capturing"}))

    # Device 99 does not exist, so the direct path must be attempted and fail clearly.
    with pytest.raises(RuntimeError, match="could not be opened"):
        BenchCamera(settings).frames(1)
