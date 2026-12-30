#!/usr/bin/env python3
"""Verify that the installable ctf-web mirror matches the canonical CTF skill."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "CTF" / "ctf-web"
MIRROR = ROOT / "skills" / "ctf-web"


def collect(directory: Path) -> dict[str, bytes]:
    if not directory.is_dir():
        raise FileNotFoundError(directory)
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def main() -> int:
    try:
        canonical = collect(CANONICAL)
        mirror = collect(MIRROR)
    except FileNotFoundError as exc:
        print(f"Missing skill directory: {exc}", file=sys.stderr)
        return 1

    mismatches = []
    for path in sorted(canonical.keys() | mirror.keys()):
        if path not in canonical:
            mismatches.append(f"Only in mirror: {path}")
        elif path not in mirror:
            mismatches.append(f"Missing from mirror: {path}")
        elif canonical[path] != mirror[path]:
            mismatches.append(f"Content differs: {path}")

    if mismatches:
        print("\n".join(mismatches), file=sys.stderr)
        return 1
    print(f"ctf-web mirror matches: {len(canonical)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
