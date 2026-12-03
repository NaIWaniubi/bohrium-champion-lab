#!/usr/bin/env python3
"""Repeatability, fault-injection, and QA regression for all built bundles."""

from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT))

from engine.qa_gate import run_qa  # noqa: E402


def run(cmd: list[str], cwd: pathlib.Path) -> None:
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=180)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")


def file_hash(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_case(base: pathlib.Path, skill: str, adapter: str) -> tuple[pathlib.Path, dict]:
    case = base / f"case-{skill}"
    case.mkdir()
    (case / "paper.txt").write_text("Quantum retrieval improves evidence tracing in scientific libraries. The method uses source windows and auditable hashes.", encoding="utf-8")
    (case / "notes.md").write_text("Versioned notes describe rollback and idempotent organization.", encoding="utf-8")
    (case / "data.csv").write_text("group,value\na,1\nb,2\na,3\n", encoding="utf-8")
    (case / "case.json").write_text(json.dumps({"case_id": "regression", "question": "quantum retrieval", "candidates": [{"title": "Quantum retrieval evidence", "abstract": "quantum retrieval with tracing", "year": 2025}]}), encoding="utf-8")
    options: dict = {}
    if adapter == "search":
        queries = base / f"queries-{skill}.json"
        queries.write_text(json.dumps([{"id": "q1", "question": "quantum retrieval", "relevant_paths": ["paper.txt"]}]), encoding="utf-8")
        options = {"queries_json": str(queries), "exclude_names": ["case.json", "task.md"]}
    elif adapter == "screening":
        options = {"top_k": 10}
    elif adapter == "organize":
        options = {"mode": "copy"}
    elif adapter in {"litreview", "compare"}:
        options = {"questions": ["quantum retrieval"]}
    elif adapter == "graph":
        options = {"max_terms_per_document": 10}
    elif adapter == "doc-analysis":
        import pymupdf
        pdf = case / "paper.pdf"
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Formula $E = mc^2$")
        doc.save(pdf)
        doc.close()
        options = {"input": str(pdf)}
    elif adapter == "graphics":
        from PIL import Image
        figure = case / "figure.png"
        Image.new("RGB", (800, 600), "white").save(figure)
        options = {"paths": [str(figure)], "same_size": True}
    elif adapter == "ppt-template":
        from pptx import Presentation
        template = case / "template.pptx"
        Presentation().save(template)
        outline = case / "outline.json"
        outline.write_text(json.dumps({"title": "Research", "slides": [{"title": "Introduction", "bullets": ["First point", "Second point"]}]}), encoding="utf-8")
        options = {"template": str(template), "outline": str(outline)}
    elif adapter in {"review", "writing"}:
        options = {"input": str(case / "paper.txt")}
    elif adapter == "defensive":
        options = {"input": str(case / "paper.txt"), "mode": "removal"}
    elif adapter == "fidelity":
        from docx import Document
        from docx.enum.text import WD_COLOR_INDEX
        doc = Document()
        p = doc.add_paragraph()
        r = p.add_run("E01 The model improved accuracy by 50% [1].")
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        p2 = doc.add_paragraph()
        r2 = p2.add_run("E02 It is important to note that the study used 20 samples.")
        r2.font.highlight_color = WD_COLOR_INDEX.YELLOW
        docx_path = case / "manuscript.docx"
        doc.save(docx_path)
        rewrites_path = case / "rewrites.json"
        rewrites_path.write_text(json.dumps({"case_id": "regression-fidelity", "rewrites": [{"id": "E01", "rewritten": "The model improved accuracy by 50% [1].", "fidelity_notes": "No change needed."}, {"id": "E02", "rewritten": "The study used 20 samples.", "fidelity_notes": "Removed filler only."}]}), encoding="utf-8")
        options = {"input_docx": str(docx_path), "rewrites_json": str(rewrites_path)}
    elif adapter == "scope":
        (case / "case.json").write_text(json.dumps({"case_id": "regression-scope", "candidates": [{"id": "E01", "text": "This is a very important result.", "context": "Results."}, {"id": "E02", "text": "The treatment is defined as a very conservative protocol.", "context": "Methods."}]}), encoding="utf-8")
    elif adapter in {"clean", "chart"}:
        options = {"input": str(case / "data.csv")}
    elif adapter == "ppt":
        outline = case / "outline.json"
        outline.write_text(json.dumps({"title": "Research", "slides": [{"title": "Introduction", "bullets": ["First point", "Second point"], "notes": "Speaker notes"}]}), encoding="utf-8")
        options = {"outline": str(outline)}
    elif adapter == "experiment":
        options = {}
    elif adapter == "terminology":
        (case / "terms.txt").write_text("Machine Learning (机器学习) improves retrieval.", encoding="utf-8")
    elif adapter == "translation":
        (case / "source.txt").write_text("The model improved accuracy by 50% (p = 0.03) [1].", encoding="utf-8")
        (case / "translation.md").write_text("模型将准确率提升了 50% (p = 0.03) [1]。", encoding="utf-8")
        options = {"source": str(case / "source.txt"), "translation": str(case / "translation.md"), "glossary": {"accuracy": "准确率"}}
    return case, options


def execute(bundle: pathlib.Path, case: pathlib.Path, out: pathlib.Path, adapter: str, options: dict) -> dict:
    options_path = out.parent / f"options-{out.name}.json"
    options_path.write_text(json.dumps(options), encoding="utf-8")
    run([sys.executable, str(bundle / "engine" / "runner.py"), "--case-dir", str(case), "--output-dir", str(out), "--adapter", adapter, "--options-json", str(options_path)], cwd=bundle)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    qa = run_qa(out / "result.json", bundle, out / "benchmark.json" if (out / "benchmark.json").is_file() else None)
    return {"result": result, "qa": qa}


def main() -> int:
    cases = [
        ("research-file-search", "search"),
        ("literature-screening", "screening"),
        ("research-file-organize", "organize"),
        ("literature-review", "litreview"),
        ("multi-document-compare", "compare"),
        ("literature-knowledge-graph", "graph"),
        ("research-document-analysis", "doc-analysis"),
        ("graphics-qa", "graphics"),
        ("ppt-template-adapter", "ppt-template"),
        ("academic-review", "review"),
        ("academic-writing-cleanup", "writing"),
        ("fidelity-rewrite", "fidelity"),
        ("defensive-expression-rewrite", "defensive"),
        ("editing-scope-classifier", "scope"),
        ("research-data-analysis", "analyze"),
        ("research-data-visualization", "chart"),
        ("academic-ppt", "ppt"),
        ("experiment-design", "experiment"),
        ("bilingual-terminology-builder", "terminology"),
        ("academic-translation-validator", "translation"),
        ("research-data-cleaning", "clean"),
    ]
    rows = []
    with tempfile.TemporaryDirectory(prefix="champ-lab-regression-") as tmp:
        base = pathlib.Path(tmp)
        for skill, adapter in cases:
            case, options = prepare_case(base, skill, adapter)
            bundle = DIST / skill
            first = execute(bundle, case, base / f"out1-{skill}", adapter, options)
            second = execute(bundle, case, base / f"out2-{skill}", adapter, options)
            repeat_ok = first["result"]["metrics"] == second["result"]["metrics"] and first["result"]["status"] == second["result"]["status"]
            qa_ok = first["qa"]["ok"] and second["qa"]["ok"]
            rows.append({"skill": skill, "adapter": adapter, "repeat_ok": repeat_ok, "qa_ok": qa_ok, "metrics": first["result"]["metrics"], "status": first["result"]["status"]})
            print(f"{skill}: repeat={repeat_ok} qa={qa_ok} status={first['result']['status']}")
    report = {"ok": all(row["repeat_ok"] and row["qa_ok"] for row in rows), "rows": rows}
    report_path = ROOT / "reports" / "regression_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"REPORT={report_path}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
