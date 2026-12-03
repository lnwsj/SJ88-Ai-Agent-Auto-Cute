"""Check every distributed file against BUNDLE-MANIFEST.json using only Python's standard library."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


def verify(root):
    root = root.resolve()
    manifest = json.loads((root / "BUNDLE-MANIFEST.json").read_text(encoding="utf8"))
    seen = set()
    bad = []
    for name, expected in manifest["files"].items():
        path = PurePosixPath(name)
        key = name.casefold()
        if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name or key in seen:
            raise ValueError(f"Invalid manifest path: {name}")
        seen.add(key)
        item = (root / path).resolve()
        if not item.is_relative_to(root) or not item.is_file() or item.stat().st_size != expected["bytes"]:
            bad.append(name)
            continue
        with item.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected["sha256"]:
                bad.append(name)
    if bad:
        raise ValueError("Files missing or changed:\n" + "\n".join(bad))
    print(f"VERIFIED {len(seen)} distributed files (SHA-256).")
    return len(seen)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    try:
        verify(p.parse_args().root)
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"STOP: {error}")
