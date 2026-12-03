"""CLI executable for auditable research-file organization skills."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json, file_manifest
from .extract import ExtractionError, extract_text
from .organize import FileOrganizer
from .report import render_report

_DEFAULT_RULES = {
    "categories": [
        {"name": "papers", "suffixes": [".pdf"], "keywords": []},
        {"name": "notes", "suffixes": [".md", ".txt"], "keywords": []},
        {"name": "data", "suffixes": [".csv", ".tsv", ".xlsx", ".json"], "keywords": []},
        {"name": "slides", "suffixes": [".pptx"], "keywords": []},
        {"name": "images", "suffixes": [".png", ".jpg", ".jpeg", ".tif", ".tiff"], "keywords": []},
    ],
    "fallback": "other",
}


def _load_rules(path: pathlib.Path | None) -> dict[str, Any]:
    if path is None:
        return _DEFAULT_RULES
    return json.loads(path.read_text(encoding="utf-8"))


def _metadata(path: pathlib.Path) -> dict[str, Any]:
    try:
        doc = extract_text(path, ocr=False)
    except ExtractionError:
        return {"title": path.stem, "year": ""}
    text = doc["text"]
    year_match = re.search(r"\b(19|20)\d{2}\b", text[:4000] or path.stem)
    return {**doc.get("metadata", {}), "title": doc.get("metadata", {}).get("title") or path.stem, "year": year_match.group(0) if year_match else ""}


def run(input_dir: pathlib.Path, output_dir: pathlib.Path, rules_path: pathlib.Path | None = None, *, mode: str = "copy") -> dict[str, Any]:
    rules = _load_rules(rules_path)

    def classify(path: pathlib.Path, meta: dict[str, Any]) -> str:
        suffix = path.suffix.lower()
        text = f"{path.stem} {meta.get('title', '')}".lower()
        for category in rules.get("categories", []):
            if suffix in {str(item).lower() for item in category.get("suffixes", [])}:
                return str(category["name"])
            if any(str(keyword).lower() in text for keyword in category.get("keywords", [])):
                return str(category["name"])
        return str(rules.get("fallback", "other"))

    def name(path: pathlib.Path, meta: dict[str, Any]) -> str:
        title = re.sub(r"[<>:\"/\\|?*]", "_", str(meta.get("title") or path.stem)).strip()
        year = str(meta.get("year") or "").strip()
        return f"{year}-{title}{path.suffix.lower()}" if year else f"{title}{path.suffix.lower()}"

    organizer = FileOrganizer(input_dir, output_dir)
    plan = organizer.plan(classify=classify, name=name, metadata=_metadata)
    applied = organizer.apply(plan, mode=mode)
    result = build_result(
        case_id=input_dir.name,
        status="success" if not plan.duplicates else "partial",
        outputs={
            "applied": applied["applied"],
            "skipped": applied["skipped"],
            "duplicates": applied["duplicates"],
            "versions": applied["versions"],
            "manifest": file_manifest(output_dir, exclude=[".bohrium-organized", ".bohrium-organizer-journal.jsonl"]),
        },
        evidence=[
            {"path": op["target"], "sha256": op["sha256"], "quote": f"source={op['source']}"}
            for op in applied["applied"]
        ],
        uncertainty=[f"duplicate: {item['path']} -> {item['duplicate_of']}" for item in plan.duplicates],
        changes=applied["applied"],
        metrics={
            "input_files": len(list(input_dir.rglob("*"))),
            "applied": len(applied["applied"]),
            "skipped": len(applied["skipped"]),
            "duplicates": len(plan.duplicates),
            "version_families": len(plan.versions),
        },
    )
    validate_result(result, required_outputs=("applied", "duplicates", "versions", "manifest"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--rules-json", default="")
    parser.add_argument("--mode", choices=["copy", "move"], default="copy")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    output_dir = pathlib.Path(args.output_dir)
    if args.rollback:
        result = FileOrganizer(pathlib.Path(args.input_dir), output_dir).rollback()
    else:
        result = run(
            pathlib.Path(args.input_dir),
            output_dir,
            pathlib.Path(args.rules_json) if args.rules_json else None,
            mode=args.mode,
        )
    print(json.dumps(result, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
