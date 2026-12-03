"""Validate a Skill bundle against the published runtime and resource contract."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
from typing import Any

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
_GITHUB_RE = re.compile(r"^https://github\.com/[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}(?:/[^\s]*)?$")


class BundleError(ValueError):
    pass


def _text_files(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(path for path in root.rglob("*") if path.is_file() and ".git" not in path.parts)


def validate_bundle(root: str | os.PathLike[str], *, require_github: bool = True) -> dict[str, Any]:
    root_path = pathlib.Path(root)
    if not root_path.is_dir():
        raise BundleError(f"bundle directory not found: {root_path}")
    files = _text_files(root_path)
    errors: list[str] = []
    warnings: list[str] = []
    if len(files) > MAX_FILES:
        errors.append(f"too many files: {len(files)} > {MAX_FILES}")
    total = 0
    for path in files:
        size = path.stat().st_size
        total += size
        if size > MAX_FILE_BYTES:
            errors.append(f"file too large: {path.relative_to(root_path)} {size} > {MAX_FILE_BYTES}")
        if path.is_symlink():
            errors.append(f"symlink not allowed: {path.relative_to(root_path)}")
        if path.suffix.lower() in {".md", ".txt", ".json", ".yaml", ".yml", ".py", ".js", ".mjs", ".ts"}:
            try:
                path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                errors.append(f"not UTF-8: {path.relative_to(root_path)}")
    if total > MAX_TOTAL_BYTES:
        errors.append(f"total too large: {total} > {MAX_TOTAL_BYTES}")

    skill = root_path / "SKILL.md"
    if not skill.is_file():
        errors.append("missing SKILL.md")
    else:
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---"):
            errors.append("SKILL.md missing YAML frontmatter")
        else:
            parts = text.split("---", 2)
            if len(parts) < 3 or "name:" not in parts[1] or "description:" not in parts[1]:
                errors.append("SKILL.md frontmatter requires name and description")

    github_url = ""
    if require_github:
        url_file = root_path / "GITHUB_URL.txt"
        if not url_file.is_file():
            errors.append("missing GITHUB_URL.txt")
        else:
            lines = [line.strip() for line in url_file.read_text(encoding="utf-8").splitlines() if line.strip()]
            if not lines:
                errors.append("GITHUB_URL.txt is empty")
            else:
                github_url = lines[0]
                if not _GITHUB_RE.match(github_url):
                    errors.append(f"invalid GitHub URL: {github_url}")
                if len(lines) > 1:
                    warnings.append(f"relative work path specified: {lines[1]}")

    return {
        "ok": not errors,
        "root": str(root_path),
        "files": len(files),
        "total_bytes": total,
        "max_files": MAX_FILES,
        "max_file_bytes": MAX_FILE_BYTES,
        "max_total_bytes": MAX_TOTAL_BYTES,
        "github_url": github_url,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle")
    parser.add_argument("--no-github", action="store_true")
    args = parser.parse_args()
    report = validate_bundle(args.bundle, require_github=not args.no_github)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
