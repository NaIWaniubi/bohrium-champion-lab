#!/usr/bin/env python3
"""Smoke-test every built Skill bundle through its real CLI entrypoint."""

from __future__ import annotations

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
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="champ-lab-smoke-") as tmp:
        base = pathlib.Path(tmp)
        corpus = base / "corpus"
        corpus.mkdir()
        (corpus / "paper.txt").write_text("Quantum retrieval improves evidence tracing in scientific libraries.", encoding="utf-8")
        (corpus / "notes.md").write_text("Versioned notes describe rollback and idempotent organization.", encoding="utf-8")
        (corpus / "data.csv").write_text("group,value\na,1\nb,2\n", encoding="utf-8")
        queries = base / "queries.json"
        queries.write_text(json.dumps([{"id": "q1", "question": "quantum retrieval", "relevant_paths": ["paper.txt"]}]), encoding="utf-8")

        cases = [
            ("research-file-search", "search", {"queries_json": str(queries), "exclude_names": ["case.json", "task.md"]}),
            ("literature-screening", "screening", {"top_k": 10}),
            ("research-file-organize", "organize", {"mode": "copy"}),
            ("literature-review", "litreview", {"questions": ["quantum retrieval"]}),
            ("multi-document-compare", "compare", {"questions": ["quantum retrieval"]}),
            ("literature-knowledge-graph", "graph", {"max_terms_per_document": 10}),
            ("research-document-analysis", "doc-analysis", {"input": "paper.pdf"}),
            ("graphics-qa", "graphics", {"paths": ["figure.png"], "same_size": True}),
            ("ppt-template-adapter", "ppt-template", {"template": "template.pptx", "outline": "outline.json"}),
            ("academic-review", "review", {"input": "paper.txt"}),
            ("academic-writing-cleanup", "writing", {"input": "paper.txt", "mode": "defensive"}),
            ("fidelity-rewrite", "fidelity", {"input_docx": "manuscript.docx", "rewrites_json": "rewrites.json"}),
            ("defensive-expression-rewrite", "defensive", {"input": "paper.txt", "mode": "removal"}),
            ("editing-scope-classifier", "scope", {}),
            ("research-data-analysis", "analyze", {}),
            ("research-data-visualization", "chart", {"input": "data.csv", "kind": "line"}),
            ("academic-ppt", "ppt", {"outline": "outline.json"}),
            ("experiment-design", "experiment", {}),
            ("bilingual-terminology-builder", "terminology", {}),
            ("academic-translation-validator", "translation", {"source": "source.txt", "translation": "translation.md", "glossary": {"accuracy": "准确率"}}),
            ("research-data-cleaning", "clean", {"input": "data.csv"}),
        ]
        for skill, adapter, options in cases:
            bundle = DIST / skill
            case_dir = base / f"case-{skill}"
            case_dir.mkdir()
            for path in corpus.iterdir():
                (case_dir / path.name).write_bytes(path.read_bytes())
            if adapter == "screening":
                (case_dir / "case.json").write_text(
                    json.dumps({"case_id": "smoke-screening", "question": "quantum retrieval", "candidates": [{"title": "Quantum retrieval evidence", "abstract": "quantum retrieval with tracing", "year": 2025}]}),
                    encoding="utf-8",
                )
            if adapter == "review":
                options = {**options, "input": str(case_dir / "paper.txt")}
            if adapter == "writing":
                options = {**options, "input": str(case_dir / "paper.txt")}
            if adapter == "defensive":
                options = {**options, "input": str(case_dir / "paper.txt")}
            if adapter == "fidelity":
                from docx import Document
                from docx.enum.text import WD_COLOR_INDEX
                doc = Document()
                p = doc.add_paragraph()
                r = p.add_run("E01 The model improved accuracy by 50% [1].")
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
                p2 = doc.add_paragraph()
                r2 = p2.add_run("E02 It is important to note that the study used 20 samples.")
                r2.font.highlight_color = WD_COLOR_INDEX.YELLOW
                docx_path = case_dir / "manuscript.docx"
                doc.save(docx_path)
                rewrites_path = case_dir / "rewrites.json"
                rewrites_path.write_text(json.dumps({"case_id": "smoke-fidelity", "rewrites": [{"id": "E01", "rewritten": "The model improved accuracy by 50% [1].", "fidelity_notes": "No change needed."}, {"id": "E02", "rewritten": "The study used 20 samples.", "fidelity_notes": "Removed filler only."}]}), encoding="utf-8")
                options = {**options, "input_docx": str(docx_path), "rewrites_json": str(rewrites_path)}
            if adapter == "scope":
                (case_dir / "case.json").write_text(json.dumps({"case_id": "smoke-scope", "candidates": [{"id": "E01", "text": "This is a very important result.", "context": "Results."}, {"id": "E02", "text": "The treatment is defined as a very conservative protocol.", "context": "Methods."}]}), encoding="utf-8")
            if adapter == "clean":
                options = {**options, "input": str(case_dir / "data.csv")}
            if adapter == "chart":
                options = {**options, "input": str(case_dir / "data.csv")}
            if adapter == "ppt":
                outline_path = case_dir / "outline.json"
                outline_path.write_text(json.dumps({"title": "Research", "slides": [{"title": "Introduction", "bullets": ["First point", "Second point"], "notes": "Speaker notes"}]}), encoding="utf-8")
                options = {**options, "outline": str(outline_path)}
            if adapter == "experiment":
                (case_dir / "case.json").write_text(json.dumps({"case_id": "smoke-exp", "question": "Does treatment improve yield?", "independent_variables": ["treatment"], "dependent_variables": ["yield"]}), encoding="utf-8")
            if adapter == "terminology":
                (case_dir / "terms.txt").write_text("Machine Learning (机器学习) improves retrieval.", encoding="utf-8")
            if adapter == "translation":
                (case_dir / "source.txt").write_text("The model improved accuracy by 50% (p = 0.03) [1].", encoding="utf-8")
                (case_dir / "translation.md").write_text("模型将准确率提升了 50% (p = 0.03) [1]。", encoding="utf-8")
                options = {**options, "source": str(case_dir / "source.txt"), "translation": str(case_dir / "translation.md")}
            if adapter == "doc-analysis":
                import pymupdf
                pdf_path = case_dir / "paper.pdf"
                pdf = pymupdf.open()
                page = pdf.new_page()
                page.insert_text((72, 72), "Formula $E = mc^2$")
                pdf.save(pdf_path)
                pdf.close()
                options = {**options, "input": str(pdf_path)}
            if adapter == "graphics":
                from PIL import Image
                figure = case_dir / "figure.png"
                Image.new("RGB", (800, 600), "white").save(figure)
                options = {**options, "paths": [str(figure)]}
            if adapter == "ppt-template":
                from pptx import Presentation
                template = case_dir / "template.pptx"
                Presentation().save(template)
                outline = case_dir / "outline.json"
                outline.write_text(json.dumps({"title": "Research", "slides": [{"title": "Introduction", "bullets": ["First point", "Second point"]}]}), encoding="utf-8")
                options = {**options, "template": str(template), "outline": str(outline)}
            options_path = base / f"options-{skill}.json"
            options_path.write_text(json.dumps(options), encoding="utf-8")
            out = base / f"out-{skill}"
            run(
                [
                    sys.executable,
                    str(bundle / "engine" / "runner.py"),
                    "--case-dir",
                    str(case_dir),
                    "--output-dir",
                    str(out),
                    "--adapter",
                    adapter,
                    "--options-json",
                    str(options_path),
                ],
                cwd=bundle,
            )
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            if result["status"] not in {"success", "partial"}:
                raise RuntimeError(f"{skill}: bad status {result['status']}")
            qa = run_qa(out / "result.json", bundle, out / "benchmark.json" if (out / "benchmark.json").is_file() else None)
            if not qa["ok"]:
                raise RuntimeError(f"{skill}: QA gates failed: {qa}")
            print(f"{skill}: {result['status']} {result['metrics']} QA={qa['passed']}/{qa['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
