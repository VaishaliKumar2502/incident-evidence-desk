#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/corpus/manifest.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    manifest = json.loads(MANIFEST.read_text())
    entries = manifest.get("entries", [])
    if not entries:
        print("manifest has no entries", file=sys.stderr)
        return 1
    seen = set()
    errors = []
    for entry in entries:
        rel = entry["path"]
        if rel in seen:
            errors.append(f"duplicate path: {rel}")
        seen.add(rel)
        path = ROOT / rel
        if not path.exists():
            errors.append(f"missing file: {rel}")
            continue
        actual = sha256(path)
        if actual != entry["sha256"]:
            errors.append(f"hash mismatch: {rel}")
        if path.stat().st_size != entry["bytes"]:
            errors.append(f"byte size mismatch: {rel}")
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1
    print(f"manifest ok: {len(entries)} entries verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
