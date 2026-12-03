"""Multi-document comparison matrices with source-grounded evidence."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .extract import ExtractionError, extract_text
from .index import BM25Index, build_chunks
from .report import render_report


def compare(input_dir: pathlib.Path, output_dir: pathlib.Path, questions: list[str]) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    documents: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.name in {"case.json", "task.md"}:
            continue
        try:
            doc = extract_text(path, ocr=True)
            doc["path"] = path.relative_to(input_dir).as_posix()
            documents.append(doc)
        except ExtractionError as exc:
            warnings.append(f"{path.name}: {exc}")
    chunks = build_chunks(documents, max_chars=1200, overlap=160)
    index = BM25Index(chunks)
    matrix: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for question in questions:
        hits = index.search(question, limit=max(20, len(documents) * 3))
        by_doc: dict[str, dict[str, Any]] = {}
        for hit in hits:
            if hit.chunk.path in by_doc:
                continue
            by_doc[hit.chunk.path] = {
                "document": hit.chunk.path,
                "finding": hit.chunk.text,
                "page": hit.chunk.page,
                "sha256": hit.chunk.sha256,
                "score": round(hit.score, 6),
                "matched_terms": list(hit.matched_terms),
            }
            evidence.append({"path": hit.chunk.path, "page": hit.chunk.page, "sha256": hit.chunk.sha256, "quote": hit.chunk.text})
        rows = list(by_doc.values())
        terms = [set(row["matched_terms"]) for row in rows]
        consensus = sorted(set.intersection(*terms)) if terms else []
        conflict_markers = []
        for row in rows:
            if re.search(r"\b(however|but|contrary|in contrast|not significant|decrease|increase)\b", row["finding"], flags=re.I):
                conflict_markers.append(row["document"])
        matrix.append({"question": question, "documents": rows, "shared_terms": consensus, "potential_conflict_documents": conflict_markers})

    atomic_write_json(output_dir / "comparison.json", {"matrix": matrix, "warnings": warnings})
    lines = ["# Multi-document Comparison", ""]
    for item in matrix:
        lines += [f"## {item['question']}", "", "| Document | Score | Finding |", "|---|---:|---|"]
        for row in item["documents"]:
            finding = row["finding"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {row['document']} | {row['score']} | {finding} |")
        lines += ["", f"Shared terms: {', '.join(item['shared_terms']) or 'none'}", f"Potential conflict documents: {', '.join(item['potential_conflict_documents']) or 'none'}", ""]
    (output_dir / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = build_result(
        case_id=input_dir.name,
        status="success" if documents and not warnings else "partial",
        outputs={"comparison_path": "comparison.json", "matrix": matrix},
        evidence=evidence,
        uncertainty=warnings,
        metrics={"documents": len(documents), "questions": len(questions), "matrix_rows": sum(len(item["documents"]) for item in matrix)},
    )
    validate_result(result, required_outputs=("comparison_path", "matrix"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--questions-json", required=True)
    args = parser.parse_args()
    data = json.loads(pathlib.Path(args.questions_json).read_text(encoding="utf-8"))
    questions = data if isinstance(data, list) else data.get("questions", [])
    result = compare(pathlib.Path(args.input_dir), pathlib.Path(args.output_dir), [str(item) for item in questions])
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
