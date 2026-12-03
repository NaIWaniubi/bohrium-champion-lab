"""Build a source-grounded document–term knowledge graph."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from collections import Counter
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .extract import ExtractionError, extract_text
from .index import tokenize
from .report import render_report

_STOP = set("the a an and or but if then than of to in on at by for from with without within into over under is are was were be been being this that these those it its as we our you your they their he she i not no yes can could may might will would should do does did done have has had using use used based study result results method methods paper data analysis".split())


def _terms(text: str, limit: int) -> list[str]:
    counts = Counter(term for term in tokenize(text) if len(term) >= 3 and term not in _STOP and not term.isdigit())
    return [term for term, _ in counts.most_common(limit)]


def build_graph(input_dir: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    max_terms = int(options.get("max_terms_per_document", 30))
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
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for doc in documents:
        doc_id = "doc:" + doc["path"]
        nodes.append({"id": doc_id, "type": "document", "label": doc["path"], "path": doc["path"], "sha256": doc.get("sha256", "")})
        counts = Counter(term for term in tokenize(doc["text"]) if len(term) >= 3 and term not in _STOP and not term.isdigit())
        for term, count in counts.most_common(max_terms):
            term_id = "term:" + term
            if not any(node["id"] == term_id for node in nodes):
                nodes.append({"id": term_id, "type": "term", "label": term})
            edges.append({"source": doc_id, "target": term_id, "weight": count, "type": "mentions"})
    graph = {"nodes": nodes, "edges": edges, "warnings": warnings}
    atomic_write_json(output_dir / "graph.json", graph)
    dot = ["digraph G {", "  rankdir=LR;"]
    for node in nodes:
        label = node["label"].replace('"', '\\"')
        dot.append(f'  "{node["id"]}" [label="{label}"];')
    for edge in edges:
        dot.append(f'  "{edge["source"]}" -> "{edge["target"]}" [weight={edge["weight"]}];')
    dot.append("}")
    (output_dir / "graph.dot").write_text("\n".join(dot) + "\n", encoding="utf-8")
    html = ["<!doctype html><html><head><meta charset='utf-8'><title>Knowledge Graph</title></head><body><h1>Knowledge Graph</h1><ul>"]
    for node in nodes:
        html.append(f"<li>{node['type']}: {node['label']}</li>")
    html.append("</ul></body></html>")
    (output_dir / "graph.html").write_text("".join(html), encoding="utf-8")
    result = build_result(
        case_id=input_dir.name,
        status="success" if documents and not warnings else "partial",
        outputs={"graph_path": "graph.json", "dot_path": "graph.dot", "html_path": "graph.html", "graph": graph},
        evidence=[{"path": doc["path"], "quote": doc["text"][:1200]} for doc in documents],
        uncertainty=warnings,
        metrics={"documents": len(documents), "nodes": len(nodes), "edges": len(edges), "terms": sum(node["type"] == "term" for node in nodes)},
    )
    validate_result(result, required_outputs=("graph_path", "dot_path", "html_path", "graph"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = build_graph(pathlib.Path(args.input_dir), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
