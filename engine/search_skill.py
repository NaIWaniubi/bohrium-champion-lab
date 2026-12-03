"""CLI executable for research-file search and evidence extraction skills."""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any

from .benchmark import QueryCase, evaluate_index
from .contracts import build_result, validate_result
from .evidence import atomic_write_json, file_manifest
from .extract import ExtractionError, extract_text
from .index import BM25Index, build_chunks
from .report import render_report


def _load_queries(path: pathlib.Path | None) -> list[QueryCase]:
    if path is None:
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("queries", [])
    return [
        QueryCase(
            case_id=str(row["id"]),
            query=str(row["question"]),
            relevant_paths=frozenset(row.get("relevant_paths", [])),
        )
        for row in rows
    ]


def run(input_dir: pathlib.Path, output_dir: pathlib.Path, queries_path: pathlib.Path | None = None, *, exclude_names: set[str] | None = None) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    excluded = exclude_names or set()
    documents: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.name in excluded:
            continue
        try:
            doc = extract_text(path, ocr=True)
            doc["path"] = path.relative_to(input_dir).as_posix()
            documents.append(doc)
        except ExtractionError as exc:
            warnings.append(f"{path.name}: {exc}")
    chunks = build_chunks(documents)
    index = BM25Index(chunks)
    queries = _load_queries(queries_path)
    benchmark = evaluate_index(index, queries, k=5) if queries else None

    evidence: list[dict[str, Any]] = []
    hit_rows: list[dict[str, Any]] = []
    for query in queries:
        for hit in index.search(query.query, limit=5):
            row = {
                "query_id": query.case_id,
                "path": hit.chunk.path,
                "page": hit.chunk.page,
                "sha256": hit.chunk.sha256,
                "score": round(hit.score, 6),
                "matched_terms": list(hit.matched_terms),
                "quote": hit.chunk.text,
            }
            hit_rows.append(row)
            evidence.append(
                {
                    "path": hit.chunk.path,
                    "page": hit.chunk.page,
                    "sha256": hit.chunk.sha256,
                    "quote": hit.chunk.text,
                }
            )

    result = build_result(
        case_id=input_dir.name,
        status="success" if documents and not warnings else "partial",
        outputs={
            "documents": [{"path": doc["path"], "method": doc["method"], "page_count": doc["page_count"]} for doc in documents],
            "hits": hit_rows,
            "manifest": file_manifest(input_dir),
        },
        evidence=evidence,
        uncertainty=warnings,
        metrics={
            "documents": len(documents),
            "chunks": len(chunks),
            "queries": len(queries),
            "benchmark": benchmark["summary"] if benchmark else {},
        },
    )
    validate_result(result, required_outputs=("documents", "hits", "manifest"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result, benchmark), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--queries-json", default="")
    args = parser.parse_args()
    result = run(
        pathlib.Path(args.input_dir),
        pathlib.Path(args.output_dir),
        pathlib.Path(args.queries_json) if args.queries_json else None,
    )
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
