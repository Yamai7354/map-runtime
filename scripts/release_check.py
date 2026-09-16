"""Fail closed on common public-release leaks and packaging omissions."""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_PREFIXES = ("sessions/", "media/", "data/", ".venv/", ".uv-cache/")
PRIVATE_NAMES = {".env", "id_rsa", "id_ed25519"}
SECRET_PATTERNS = (
    re.compile(r"(?:sk|hf)_[A-Za-z0-9_-]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args()
    failures: list[str] = []
    if not args.allow_dirty and git("status", "--porcelain").strip():
        failures.append("working tree is not clean")
    if not (ROOT / "LICENSE").is_file():
        failures.append("LICENSE is missing; project owner must choose the outbound license")

    tracked = tuple(line for line in git("ls-files").splitlines() if line)
    for relative in tracked:
        normalized = relative.replace("\\", "/")
        path = ROOT / relative
        if normalized.startswith(PRIVATE_PREFIXES) or path.name in PRIVATE_NAMES:
            failures.append(f"private artifact is tracked: {relative}")
            continue
        if path.is_file() and path.stat().st_size > 10 * 1024 * 1024:
            failures.append(f"tracked file exceeds 10 MiB: {relative}")
        if not path.is_file() or path.suffix.lower() in {".png", ".jpg", ".wav", ".sqlite3"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if relative == "scripts/release_check.py":
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                failures.append(f"possible secret in tracked file: {relative}")
                break

    if failures:
        print("Release check failed:")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print(f"Release check passed for {len(tracked)} tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
