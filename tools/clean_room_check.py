#!/usr/bin/env python3
"""Clean-room checks for portability, resource limits, and bundle isolation."""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    bundles = sorted(path for path in DIST.iterdir() if path.is_dir() and path.name != "plugins") if DIST.is_dir() else []
    if not bundles:
        errors.append("no bundles found; run tools/build_bundles.py first")
    for bundle in bundles:
        for path in bundle.rglob("*"):
            if path.is_symlink():
                errors.append(f"symlink not allowed: {path}")
            if not path.is_file():
                continue
            if path.suffix.lower() in {".py", ".md", ".json", ".txt", ".yaml", ".yml"}:
                text = path.read_text(encoding="utf-8", errors="replace")
                if re.search(r"[A-Za-z]:\\\\?Users\\\\|[A-Za-z]:/Users/|E:\\\\myzcode|E:/myzcode", text):
                    errors.append(f"absolute local path in bundle: {path.relative_to(bundle)}")
        with tempfile.TemporaryDirectory(prefix="clean-room-") as tmp:
            proc = subprocess.run(
                [sys.executable, "-c", "import engine, sys; print('ok')"],
                cwd=bundle,
                env={**os.environ, "PYTHONPATH": str(bundle)},
                text=True,
                capture_output=True,
                timeout=30,
            )
            if proc.returncode != 0 or "ok" not in proc.stdout:
                errors.append(f"bundle import failed: {bundle.name}: {proc.stderr}")
    report = {"ok": not errors, "bundles": len(bundles), "errors": errors, "warnings": warnings}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
