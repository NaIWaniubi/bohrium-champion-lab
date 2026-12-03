"""Target extraction and fidelity validation for numbered Word rewrite tasks."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

from .contracts import validate_result
from .evidence import atomic_write_json
from .report import render_report
from .writing import protected_spans
from .writing_quality import analyze_rewrite


def extract_targets(docx_path: pathlib.Path) -> list[dict[str, Any]]:
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX
    doc = Document(docx_path)
    rows: list[dict[str, Any]] = []
    for paragraph_index, paragraph in enumerate(doc.paragraphs):
        text = paragraph.text.strip()
        if not text:
            continue
        ids = re.findall(r"\bE\d{2}\b", text)
        highlighted = any(run.font.highlight_color == WD_COLOR_INDEX.YELLOW for run in paragraph.runs)
        if not ids and not highlighted:
            continue
        for target_id in ids or [f"P{paragraph_index+1:02d}"]:
            rows.append({"id": target_id, "original": text, "paragraph_index": paragraph_index, "highlighted": highlighted})
    return rows


def validate_rewrites(case_id: str, targets: list[dict[str, Any]], rewrites: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {str(row.get("id")): row for row in rewrites}
    expected = {str(row["id"]) for row in targets}
    missing = sorted(expected - set(by_id))
    extra = sorted(set(by_id) - expected)
    results: list[dict[str, Any]] = []
    issues: list[str] = []
    for target in targets:
        target_id = str(target["id"])
        row = by_id.get(target_id)
        if row is None:
            issues.append(f"missing rewrite: {target_id}")
            continue
        rewritten = str(row.get("rewritten", "")).strip()
        if not rewritten:
            issues.append(f"empty rewrite: {target_id}")
            continue
        before = protected_spans(str(target["original"]))
        after = protected_spans(rewritten)
        quality = analyze_rewrite(str(target["original"]), rewritten)
        fidelity_ok = before == after and quality["ok"]
        if not fidelity_ok:
            issues.append(f"fidelity/quality failure: {target_id}")
        results.append(
            {
                "id": target_id,
                "original": target["original"],
                "rewritten": rewritten,
                "fidelity_notes": row.get("fidelity_notes", ""),
                "status": "success" if fidelity_ok else "partial",
                "protected_spans_before": before,
                "protected_spans_after": after,
                "fidelity_ok": fidelity_ok,
                "quality": quality,
            }
        )
    status = "success" if not issues else "partial"
    return {
        "case_id": case_id,
        "result": results,
        "evidence": [
            {"target_id": item["id"], "original": item["original"], "rewritten": item["rewritten"], "protected_spans_before": item["protected_spans_before"], "protected_spans_after": item["protected_spans_after"]}
            for item in results
        ],
        "status": status,
        "uncertainties": issues + ([f"unexpected rewrite ids: {extra}"] if extra else []),
        "metrics": {"targets": len(targets), "rewrites": len(results), "missing": len(missing), "extra": len(extra), "fidelity_failures": sum(not item["fidelity_ok"] for item in results), "quality_failures": sum(not item["quality"]["ok"] for item in results)},
    }


def process(docx_path: pathlib.Path, rewrites_path: pathlib.Path, output_dir: pathlib.Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    targets = extract_targets(docx_path)
    data = json.loads(rewrites_path.read_text(encoding="utf-8"))
    rewrites = data if isinstance(data, list) else data.get("rewrites", [])
    result = validate_rewrites(str(data.get("case_id", docx_path.stem)) if isinstance(data, dict) else docx_path.stem, targets, rewrites)
    for key in ("case_id", "result", "evidence", "status", "uncertainties"):
        if key not in result:
            raise ValueError(f"missing required fidelity field: {key}")
    result["outputs"] = {
        "result_path": "result.json",
        "checklist_path": "fidelity_checklist.md",
        "rewrites": result["result"],
        "fidelity_ok": all(item["fidelity_ok"] for item in result["result"]),
    }
    result["changes"] = [{"operation": "rewrite", "target_id": item["id"], "status": item["status"]} for item in result["result"]]
    result["uncertainty"] = result["uncertainties"]
    for item in result["evidence"]:
        item["path"] = docx_path.name
        item["quote"] = item.get("original", "")
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "fidelity_checklist.md").write_text(
        "# Fidelity Checklist\n\n" + "\n".join(f"- {item['id']}: {item['status']}; {item['fidelity_notes']}" for item in result["result"]) + "\n",
        encoding="utf-8",
    )
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-docx", required=True)
    parser.add_argument("--rewrites-json", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = process(pathlib.Path(args.input_docx), pathlib.Path(args.rewrites_json), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
