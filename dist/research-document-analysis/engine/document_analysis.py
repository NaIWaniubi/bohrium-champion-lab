"""Formula and figure inventory for research-document analysis."""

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


def _balanced(text: str) -> bool:
    stack: list[str] = []
    pairs = {"}": "{", "]": "[", ")": "("}
    for char in text:
        if char in "{[(":
            stack.append(char)
        elif char in "}])":
            if not stack or stack.pop() != pairs[char]:
                return False
    return not stack


def formula_inventory(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    patterns = [r"\$\$(.+?)\$\$", r"\\\[(.+?)\\\]", r"\\\((.+?)\\\)", r"(?<!\$)\$([^$\n]+)\$(?!\$)"]
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.S):
            formula = match.group(1).strip()
            rows.append({"formula": formula, "start": match.start(), "line": text.count("\n", 0, match.start()) + 1, "balanced": _balanced(formula), "delimiter": pattern})
    return sorted(rows, key=lambda row: row["start"])


def figure_inventory(path: pathlib.Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if path.suffix.lower() != ".pdf":
        return rows
    try:
        import pymupdf
    except ImportError:
        return rows
    with pymupdf.open(path) as doc:
        for page_index, page in enumerate(doc, start=1):
            for image_index, image in enumerate(page.get_images(full=True), start=1):
                xref = image[0]
                info = doc.extract_image(xref)
                rows.append({"page": page_index, "image_index": image_index, "xref": xref, "width": info.get("width"), "height": info.get("height"), "ext": info.get("ext"), "bytes": len(info.get("image", b""))})
    return rows


def analyze_document(path: pathlib.Path, output_dir: pathlib.Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        doc = extract_text(path, ocr=False)
        text = doc["text"]
    except ExtractionError as exc:
        result = build_result(case_id=path.stem, status="failed", outputs={"formulas": [], "figures": []}, uncertainty=[str(exc)], metrics={"formulas": 0, "figures": 0})
        atomic_write_json(output_dir / "result.json", result)
        return result
    formulas = formula_inventory(text)
    figures = figure_inventory(path)
    report = {"source": path.name, "formulas": formulas, "figures": figures, "warnings": doc.get("warnings", [])}
    atomic_write_json(output_dir / "document_analysis.json", report)
    result = build_result(
        case_id=path.stem,
        status="success" if not doc.get("warnings") else "partial",
        outputs={"analysis_path": "document_analysis.json", "formulas": formulas, "figures": figures},
        evidence=[{"path": path.name, "quote": item["formula"], "line": item["line"]} for item in formulas],
        uncertainty=doc.get("warnings", []),
        metrics={"formulas": len(formulas), "unbalanced_formulas": sum(not item["balanced"] for item in formulas), "figures": len(figures), "pages": doc.get("page_count", 0)},
    )
    validate_result(result, required_outputs=("analysis_path", "formulas", "figures"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = analyze_document(pathlib.Path(args.input), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
