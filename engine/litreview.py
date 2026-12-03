"""Evidence-grounded, extractive literature review generation."""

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


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+|\n+", text) if len(part.strip()) >= 20]


def generate_review(input_dir: pathlib.Path, output_dir: pathlib.Path, questions: list[str]) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    documents: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            doc = extract_text(path, ocr=True)
            doc["path"] = path.relative_to(input_dir).as_posix()
            documents.append(doc)
        except ExtractionError as exc:
            warnings.append(f"{path.name}: {exc}")
    chunks = build_chunks(documents, max_chars=1200, overlap=180)
    index = BM25Index(chunks)

    sections: list[str] = ["# Literature Review", "", "## Scope and Method", ""]
    sections.append(
        f"This review is generated from {len(documents)} local documents. "
        "Claims are extractive and linked to source windows; no external facts are added."
    )
    evidence: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []
    for q_index, question in enumerate(questions, start=1):
        sections += ["", f"## Question {q_index}: {question}", ""]
        hits = index.search(question, limit=8)
        if not hits:
            sections.append("No supporting passage was found in the provided corpus.")
            continue
        for hit in hits:
            candidates = _sentences(hit.chunk.text)
            if not candidates:
                continue
            terms = set(hit.matched_terms)
            best = max(candidates, key=lambda sentence: len(terms & set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", sentence.lower()))))
            citation_id = f"C{q_index}-{len(evidence) + 1}"
            sections.append(f"- {best} [{citation_id}]")
            evidence.append(
                {
                    "citation_id": citation_id,
                    "path": hit.chunk.path,
                    "page": hit.chunk.page,
                    "sha256": hit.chunk.sha256,
                    "quote": best,
                    "score": round(hit.score, 6),
                }
            )
            references.append({"citation_id": citation_id, "path": hit.chunk.path, "page": hit.chunk.page, "sha256": hit.chunk.sha256})

    sections += ["", "## Limitations", ""]
    sections.extend(f"- {warning}" for warning in warnings)
    if not warnings:
        sections.append("- The review is limited to the provided corpus and extractive evidence windows.")
    sections += ["", "## References", ""]
    for ref in references:
        sections.append(f"- {ref['citation_id']}: {ref['path']} (page {ref['page']}, sha256 {ref['sha256']})")
    review = "\n".join(sections) + "\n"
    (output_dir / "review.md").write_text(review, encoding="utf-8")

    result = build_result(
        case_id=input_dir.name,
        status="success" if documents and not warnings else "partial",
        outputs={"review_path": "review.md", "review": review, "references": references},
        evidence=evidence,
        uncertainty=warnings,
        metrics={"documents": len(documents), "chunks": len(chunks), "questions": len(questions), "citations": len(evidence)},
    )
    validate_result(result, required_outputs=("review_path", "review", "references"))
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
    result = generate_review(pathlib.Path(args.input_dir), pathlib.Path(args.output_dir), [str(item) for item in questions])
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
