"""Bilingual terminology extraction with evidence and pending-review tables."""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import re
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .extract import ExtractionError, extract_text
from .report import render_report


def extract_terms(text: str, source: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    confirmed: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    patterns = [
        ("en_zh_parenthetical", re.compile(r"\b([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){0,4})\s*[（(]\s*([\u3400-\u9fff]{2,20})\s*[）)]")),
        ("zh_en_parenthetical", re.compile(r"([\u3400-\u9fff]{2,20})\s*[（(]\s*([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){0,4})\s*[）)]")),
    ]
    seen: set[tuple[str, str]] = set()
    for kind, pattern in patterns:
        for match in pattern.finditer(text):
            if kind == "en_zh_parenthetical":
                en, zh = match.group(1), match.group(2)
            else:
                zh, en = match.group(1), match.group(2)
            en = re.sub(r"^(?:(?:and|or|of|to|in|on|for|with|the|a|an)\s+)+", "", en.strip(), flags=re.I).strip()
            if not en:
                continue
            key = (en.lower(), zh)
            if key in seen:
                continue
            seen.add(key)
            row = {"en": en, "zh": zh, "source": source, "quote": match.group(0), "status": "confirmed", "evidence_type": kind}
            confirmed.append(row)
    for match in re.finditer(r"\b[A-Z][A-Za-z0-9-]{3,}\b", text):
        term = match.group(0)
        if term.lower() in {"this", "that", "with", "from", "into", "over", "under", "using", "based", "study", "result", "results", "method", "methods", "data", "analysis"}:
            continue
        pending.append({"en": term, "zh": "", "source": source, "quote": text[max(0, match.start()-80):match.end()+80], "status": "needs_translation", "evidence_type": "candidate_only"})
    return confirmed, pending


def build_terminology(input_dir: pathlib.Path, output_dir: pathlib.Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    confirmed: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.name in {"case.json", "task.md"}:
            continue
        try:
            doc = extract_text(path, ocr=True)
        except ExtractionError as exc:
            warnings.append(f"{path.name}: {exc}")
            continue
        rows, candidates = extract_terms(doc["text"], path.relative_to(input_dir).as_posix())
        confirmed.extend(rows)
        pending.extend(candidates)
    for name, rows in (("terminology.csv", confirmed), ("pending_evidence.csv", pending)):
        with (output_dir / name).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["en", "zh", "source", "quote", "status", "evidence_type"])
            writer.writeheader()
            writer.writerows(rows)
    report = {"confirmed": confirmed, "pending": pending, "warnings": warnings}
    atomic_write_json(output_dir / "terminology.json", report)
    result = build_result(
        case_id=input_dir.name,
        status="success" if confirmed and not warnings and not pending else "partial",
        outputs={"terminology_path": "terminology.csv", "pending_path": "pending_evidence.csv", "json_path": "terminology.json", "report": report},
        evidence=[{"path": row["source"], "quote": row["quote"]} for row in confirmed],
        uncertainty=warnings + [f"pending term: {row['en']}" for row in pending[:20]],
        metrics={"confirmed": len(confirmed), "pending": len(pending), "warnings": len(warnings)},
    )
    validate_result(result, required_outputs=("terminology_path", "pending_path", "json_path", "report"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = build_terminology(pathlib.Path(args.input_dir), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
