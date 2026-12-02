"""Bench Vision Agent: asks a vision model about the Kasa bench camera.

Default provider is Alibaba Cloud Model Studio (OpenAI-compatible mode) with
``deepseek-v4.1-flash-1017``. The API key and endpoint come from ``DASHSCOPE_API_KEY`` /
``DASHSCOPE_BASE_URL`` when set, otherwise from the active profile in the Bailian CLI
config (``~/.bailian/config.json``). ``--provider local`` uses LM Studio instead.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:12345/v1"
FALLBACK_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_CLOUD_MODEL = "deepseek-v4.1-flash-1017"


def alibaba_endpoint() -> tuple[str, str]:
    """Return (OpenAI-compatible base URL, API key) for Alibaba Cloud Model Studio."""
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    base = os.environ.get("DASHSCOPE_BASE_URL", "")
    if not key or not base:
        config_path = Path.home() / ".bailian" / "config.json"
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            profile = config[config.get("active_config", "default")]
        except (OSError, ValueError, KeyError) as exc:
            raise RuntimeError(
                "No Alibaba Cloud API key: set DASHSCOPE_API_KEY or run `bl auth login`"
            ) from exc
        key = key or profile.get("api_key", "")
        base = base or profile.get("base_url", "https://dashscope-intl.aliyuncs.com")
    base = base.rstrip("/")
    if not base.endswith("/compatible-mode/v1"):
        base += "/compatible-mode/v1"
    if not key:
        raise RuntimeError("Alibaba Cloud API key is empty")
    return base, key


def get_latest_frame(path: Path | None) -> bytes:
    """Return a JPEG: a fresh Kasa camera frame when path is None, else the file at path."""
    if path is None:
        from map_runtime.bench_mcp import BenchCamera, BenchSettings, encode_jpeg

        frame = BenchCamera(BenchSettings.from_env()).frames(1)[0]
        return encode_jpeg(frame.image)
    if not path.exists():
        raise FileNotFoundError(
            f"No camera frame found at {path}. Make sure 'Start MAP Kasa Camera.cmd' is running."
        )
    return path.read_bytes()


def discover_loaded_model(base_url: str) -> str | None:
    try:
        resp = httpx.get(f"{base_url}/models", timeout=3.0)
        if resp.status_code == 200:
            data = resp.json().get("data", [])
            # Prefer vision / gemma models first
            for item in data:
                model_id = item.get("id", "")
                if any(
                    k in model_id.lower()
                    for k in ("gemma-4", "vision", "vl", "minicpm", "llava", "moondream")
                ):
                    return model_id
            for item in data:
                model_id = item.get("id", "")
                if "embed" not in model_id and "rerank" not in model_id:
                    return model_id
    except Exception:
        pass
    return None


def ask_local_vlm(
    image_bytes: bytes,
    prompt: str,
    *,
    model: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
    stream: bool = True,
    timeout: float = 60.0,
    api_key: str | None = None,
) -> str:
    # Auto-detect model if not explicitly specified
    active_model = model or discover_loaded_model(base_url) or "google/gemma-4-12b-qat"
    img_b64 = base64.b64encode(image_bytes).decode("utf-8")

    payload: dict[str, Any] = {
        "model": active_model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"},
                    },
                ],
            }
        ],
        "stream": stream,
    }

    try:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        client = httpx.Client(timeout=timeout, headers=headers)
        if not stream:
            resp = client.post(f"{base_url}/chat/completions", json=payload)
            resp.raise_for_status()
            choice = resp.json()["choices"][0]["message"]
            return choice.get("content", "").strip()

        # Streaming tokens
        accumulated: list[str] = []
        with client.stream("POST", f"{base_url}/chat/completions", json=payload) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:].strip()
                if data_str == "[DONE]":
                    break
                import json

                try:
                    chunk = json.loads(data_str)
                    delta = chunk.get("choices", [{}])[0].get("delta", {})
                    token = delta.get("content", "")
                    if token:
                        sys.stdout.write(token)
                        sys.stdout.flush()
                        accumulated.append(token)
                except Exception:
                    continue
        print()
        return "".join(accumulated).strip()
    except httpx.ConnectError:
        raise RuntimeError(
            f"Cannot connect to {base_url}. For LM Studio, make sure the local server is ON."
        )
    except Exception as exc:
        raise RuntimeError(f"Vision model query failed: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Local Vision Agent for MAP camera & screen inspection via LM Studio"
    )
    parser.add_argument(
        "--provider",
        choices=("alibaba", "local"),
        default="alibaba",
        help="alibaba = Alibaba Cloud Model Studio (default); local = LM Studio",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=DEFAULT_BASE_URL,
        help="LM Studio URL for --provider local (default: http://127.0.0.1:12345/v1)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help=f"Model ID (default: {DEFAULT_CLOUD_MODEL} on alibaba, loaded model on local)",
    )
    parser.add_argument(
        "--image",
        type=Path,
        default=None,
        help="Image file to analyze (default: grab a fresh frame from the Kasa camera)",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="One-off prompt to ask (if not provided, launches interactive mode)",
    )
    args = parser.parse_args()

    api_key: str | None = None
    if args.provider == "alibaba":
        try:
            args.url, api_key = alibaba_endpoint()
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        model_name = args.model or DEFAULT_CLOUD_MODEL
    else:
        model_name = args.model or discover_loaded_model(args.url)
    if not model_name:
        # Check standard port 1234 as fallback
        fallback_model = discover_loaded_model(FALLBACK_BASE_URL)
        if fallback_model:
            args.url = FALLBACK_BASE_URL
            model_name = fallback_model

    print("=" * 65)
    print(f" Bench Camera Vision Agent ({args.provider})")
    print(f" Server URL: {args.url}")
    print(f" Model:      {model_name or 'Auto-detecting'}")
    print(f" Frame:      {args.image or 'live Kasa camera (fresh frame per question)'}")
    print("=" * 65)

    default_prompt = (
        "Describe in detail what you see in this camera/screen view. "
        "Read any visible text, active windows, errors, or significant objects."
    )

    if args.prompt:
        try:
            image_data = get_latest_frame(args.image)
            print(f"\nPrompt: {args.prompt}")
            print(f"Agent ({model_name}): ", end="", flush=True)
            t0 = time.perf_counter()
            ask_local_vlm(
                image_data,
                args.prompt,
                model=model_name,
                base_url=args.url,
                stream=True,
                timeout=120.0,
                api_key=api_key,
            )
            elapsed = time.perf_counter() - t0
            print(f"[{elapsed:.2f}s]\n")
            return 0
        except Exception as exc:
            print(f"\nERROR: {exc}", file=sys.stderr)
            return 1

    print("\nInteractive Vision Agent ready.")
    print("Ask any question about what the camera/screen is showing.")
    print("Press [Enter] with no text for a general screen description.")
    print("Type 'q' or 'exit' to quit.\n")

    while True:
        try:
            user_input = input("You > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting.")
            break

        if user_input.lower() in ("q", "exit", "quit"):
            break

        prompt = user_input if user_input else default_prompt

        try:
            image_data = get_latest_frame(args.image)
            print(f"\nAgent ({model_name}): ", end="", flush=True)
            t0 = time.perf_counter()
            ask_local_vlm(
                image_data,
                prompt,
                model=model_name,
                base_url=args.url,
                stream=True,
                timeout=120.0,
                api_key=api_key,
            )
            elapsed = time.perf_counter() - t0
            print(f"[{elapsed:.2f}s]\n")
        except Exception as exc:
            print(f"\nERROR: {exc}\n", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
