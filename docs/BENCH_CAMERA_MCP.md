# Bench camera for agents (MCP)

`map-bench-mcp` is a stdio MCP server that lets Claude and other agents look at the
electronics bench through the Kasa EC60 "Spot" camera (`src/map_runtime/bench_mcp.py`).

| Tool | What it returns |
| --- | --- |
| `bench_snapshot(grid=false)` | Current frame as JPEG. `grid=true` overlays a labelled 0-1 grid. |
| `bench_zoom(x0, y0, x1, y1)` | Fresh frame cropped to a 0-1 region and upscaled to 1024 px. |
| `bench_burst(count=3, interval_seconds=0.5)` | Up to 8 frames in sequence (blinking LEDs, state changes). |
| `bench_camera_status()` | Camera index and whether the MAP launcher is sharing frames. |

Every image comes with JSON metadata (capture time, source, size, mean brightness, saved
path) and a warning when the frame is nearly black. Frames are also kept in
`sessions/bench/` (`latest.jpg` plus timestamped files).

## Camera source

By default frames come from `rtsp://127.0.0.1:8754/ec60`, the Kasa camera relayed by the
bundled go2rtc bridge (`go2rtc_win64/go2rtc.yaml`). The server starts go2rtc itself if
port 8754 is closed. Each call opens the stream, discards ~1.5 s of buffered frames, and
closes it, so a call takes several seconds. Frames are 1280x720.

If the camera stops answering, its DHCP address has probably changed (it moved from
.193 to .192 on 2026-12-01). Find it by scanning for port 19443 on the LAN and update the IP
in `go2rtc.yaml`.

To use a local USB webcam instead, set `MAP_BENCH_CAMERA_URL=""`. Windows webcams allow
one owner, so in that mode: When `Start MAP Camera.cmd` is running and its
`sessions/live-camera/latest.jpg` is under 5 s old, the server reads that file. Otherwise it
opens the camera for the length of one call (about 1.5 s of warm-up for exposure) and
releases it, so it never blocks other apps between calls.

## Install and register

```powershell
uv pip install --python .venv\Scripts\python.exe "mcp>=1.2,<2"
uv pip install --python .venv\Scripts\python.exe -e . --no-deps
claude mcp add --scope user map-bench -- E:\ai\map\.venv\Scripts\map-bench-mcp.exe
```

(`uv sync --extra camera --extra agent` also works but removes extras not listed.)

Environment overrides: `MAP_BENCH_CAMERA_URL`, `MAP_BENCH_CAMERA_INDEX`, `MAP_BENCH_OUTPUT_DIR`,
`MAP_BENCH_LIVE_DIR`, `MAP_BENCH_WARMUP_SECONDS`.

## Limits

- 1280x720 means zoomed crops are interpolated; fine silkscreen or chip markings need the
  camera close to the board. (The Rocketfish USB webcam only delivers 640x480.)
- On Windows, OpenCV/numpy must be imported before the stdio transport starts; importing
  them while the stdin reader thread is blocked deadlocks DLL loading. `build_server`
  does this.
