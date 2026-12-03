#!/usr/bin/env python3
"""Verify that every bundled GitHub work link is anonymously accessible."""

from __future__ import annotations

import argparse
import json
import pathlib
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default=str(ROOT / "dist"))
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    rows = []
    for bundle in sorted(pathlib.Path(args.dist).iterdir()):
        url_file = bundle / "GITHUB_URL.txt"
        if not bundle.is_dir() or not url_file.is_file():
            continue
        url = url_file.read_text(encoding="utf-8").splitlines()[0].strip()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as response:
                rows.append({"skill": bundle.name, "url": url, "status": response.status, "ok": response.status == 200})
        except urllib.error.HTTPError as exc:
            rows.append({"skill": bundle.name, "url": url, "status": exc.code, "ok": False})
        except Exception as exc:
            rows.append({"skill": bundle.name, "url": url, "status": None, "ok": False, "error": str(exc)})
    report = {"ok": bool(rows) and all(row["ok"] for row in rows), "links": rows}
    if args.output:
        pathlib.Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
