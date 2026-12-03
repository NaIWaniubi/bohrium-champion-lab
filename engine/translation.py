"""Translation fidelity validator for protected spans and glossary consistency."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .extract import ExtractionError, extract_text
from .report import render_report
from .writing import protected_spans


def validate_translation(source: str, translated: str, glossary: dict[str, str] | None = None) -> dict[str, Any]:
    glossary = glossary or {}
    source_spans = protected_spans(source)
    translated_spans = protected_spans(translated)
    missing = [span for span in source_spans if span not in translated]
    glossary_checks = []
    for en, zh in glossary.items():
        present = en in source
        used = zh in translated if zh else False
        glossary_checks.append({"en": en, "zh": zh, "present_in_source": present, "used_in_translation": used, "status": "ok" if not present or used else "missing"})
    return {
        "fidelity_ok": not missing and all(item["status"] == "ok" for item in glossary_checks),
        "source_spans": source_spans,
        "translated_spans": translated_spans,
        "missing_spans": missing,
        "glossary_checks": glossary_checks,
        "source_chars": len(source),
        "translated_chars": len(translated),
    }


def process_translation(source_path: pathlib.Path, translation_path: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        source = extract_text(source_path, ocr=False)["text"]
    except ExtractionError as exc:
        result = build_result(case_id=source_path.stem, status="failed", outputs={"report": {}}, uncertainty=[str(exc)], metrics={"fidelity_ok": False})
        atomic_write_json(output_dir / "result.json", result)
        return result
    translated = translation_path.read_text(encoding="utf-8")
    glossary = options.get("glossary", {})
    report = validate_translation(source, translated, glossary)
    (output_dir / "validated_translation.md").write_text(translated, encoding="utf-8")
    atomic_write_json(output_dir / "translation_report.json", report)
    result = build_result(
        case_id=source_path.stem,
        status="success" if report["fidelity_ok"] else "partial",
        outputs={"translation_path": "validated_translation.md", "report_path": "translation_report.json", "report": report},
        evidence=[{"path": source_path.name, "quote": span} for span in report["source_spans"]],
        uncertainty=[] if report["fidelity_ok"] else [f"missing protected span: {span}" for span in report["missing_spans"]] + [f"glossary term not used: {item['en']} -> {item['zh']}" for item in report["glossary_checks"] if item["status"] != "ok"],
        metrics={"fidelity_ok": report["fidelity_ok"], "protected_spans": len(report["source_spans"]), "missing_spans": len(report["missing_spans"]), "glossary_terms": len(report["glossary_checks"])},
    )
    validate_result(result, required_outputs=("translation_path", "report_path", "report"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--translation", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = process_translation(pathlib.Path(args.source), pathlib.Path(args.translation), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
