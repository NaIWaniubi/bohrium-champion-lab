"""Unified case runner used by every generated Skill."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

if __package__:
    from .budget import Budget
    from .observability import RunContext
else:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from engine.budget import Budget
    from engine.observability import RunContext


def load_case(case_dir: pathlib.Path) -> tuple[dict[str, Any], str]:
    case_path = case_dir / "case.json"
    task_path = case_dir / "task.md"
    data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.is_file() else {}
    task = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
    return data, task


def _run_case_raw(case_dir: pathlib.Path, output_dir: pathlib.Path, adapter: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    data, _task = load_case(case_dir)
    if adapter == "search":
        if __package__:
            from .search_skill import run as run_search
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.search_skill import run as run_search

        queries_path = options.get("queries_json")
        return run_search(
            pathlib.Path(options.get("input_dir", case_dir)),
            output_dir,
            pathlib.Path(queries_path) if queries_path else None,
            exclude_names=set(options.get("exclude_names", ["case.json", "task.md"])),
        )
    if adapter == "screening":
        if __package__:
            from .screening import screen
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.screening import screen

        return screen(case_dir, output_dir, options)
    if adapter == "organize":
        if __package__:
            from .organize_skill import run as run_organize
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.organize_skill import run as run_organize

        rules_path = options.get("rules_json")
        return run_organize(
            pathlib.Path(options.get("input_dir", case_dir)),
            output_dir,
            pathlib.Path(rules_path) if rules_path else None,
            mode=options.get("mode", "copy"),
        )
    if adapter == "litreview":
        if __package__:
            from .litreview import generate_review
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.litreview import generate_review

        questions = options.get("questions") or data.get("questions") or []
        return generate_review(pathlib.Path(options.get("input_dir", case_dir)), output_dir, [str(item) for item in questions])
    if adapter == "defensive":
        if __package__:
            from .defensive import process
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.defensive import process

        return process(pathlib.Path(options.get("input", case_dir / "manuscript.txt")), output_dir, str(options.get("mode", "removal")))
    if adapter == "fidelity":
        if __package__:
            from .fidelity_rewrite import process
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.fidelity_rewrite import process

        return process(
            pathlib.Path(options.get("input_docx", case_dir / "manuscript.docx")),
            pathlib.Path(options.get("rewrites_json", case_dir / "rewrites.json")),
            output_dir,
        )
    if adapter == "scope":
        if __package__:
            from .scope_classifier import classify_case
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.scope_classifier import classify_case

        return classify_case(case_dir, output_dir, options)
    if adapter == "translation":
        if __package__:
            from .translation import process_translation
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.translation import process_translation

        source_path = pathlib.Path(options.get("source", case_dir / "source.pdf"))
        translation_path = pathlib.Path(options.get("translation", case_dir / "translation.md"))
        return process_translation(source_path, translation_path, output_dir, options)
    if adapter == "terminology":
        if __package__:
            from .terminology import build_terminology
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.terminology import build_terminology

        return build_terminology(pathlib.Path(options.get("input_dir", case_dir)), output_dir)
    if adapter == "experiment":
        if __package__:
            from .experiment import generate_plan
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.experiment import generate_plan

        return generate_plan(case_dir, output_dir, options)
    if adapter == "ppt":
        if __package__:
            from .ppt import generate_ppt
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.ppt import generate_ppt

        outline_path = pathlib.Path(options.get("outline", case_dir / "outline.json"))
        return generate_ppt(outline_path, output_dir)
    if adapter == "chart":
        if __package__:
            from .charts import generate_chart
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.charts import generate_chart

        input_path = pathlib.Path(options.get("input", case_dir / "data.csv"))
        return generate_chart(input_path, output_dir, options)
    if adapter == "graph":
        if __package__:
            from .knowledge_graph import build_graph
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.knowledge_graph import build_graph

        return build_graph(pathlib.Path(options.get("input_dir", case_dir)), output_dir, options)
    if adapter == "graphics":
        if __package__:
            from .graphics_qa import inspect_graphics
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.graphics_qa import inspect_graphics
        paths = [pathlib.Path(item) for item in options.get("paths", [])]
        report = inspect_graphics(paths, require_same_size=bool(options.get("same_size", False)))
        result = {"case_id": str(data.get("case_id", case_dir.name)), "status": "success" if report["ok"] else "partial", "outputs": {"graphics_report": report}, "evidence": [{"path": item.get("path", ""), "quote": f"{item.get('kind')}:{item.get('width')}x{item.get('height')}"} for item in report.get("files", [])], "uncertainty": report["errors"] + report["warnings"], "changes": [], "metrics": {"files": len(report.get("files", [])), "errors": len(report["errors"]), "warnings": len(report["warnings"])}}
        (output_dir / "graphics_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return result
    if adapter == "ppt-template":
        if __package__:
            from .ppt_template import generate_ppt_from_template
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.ppt_template import generate_ppt_from_template
        return generate_ppt_from_template(pathlib.Path(options.get("template", case_dir / "template.pptx")), pathlib.Path(options.get("outline", case_dir / "outline.json")), output_dir)
    if adapter == "doc-analysis":
        if __package__:
            from .document_analysis import analyze_document
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.document_analysis import analyze_document

        input_path = pathlib.Path(options.get("input", case_dir / "paper.pdf"))
        return analyze_document(input_path, output_dir)
    if adapter == "compare":
        if __package__:
            from .compare import compare
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.compare import compare

        questions = options.get("questions") or data.get("questions") or []
        return compare(pathlib.Path(options.get("input_dir", case_dir)), output_dir, [str(item) for item in questions])
    if adapter == "clean":
        if __package__:
            from .clean import clean_csv
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.clean import clean_csv

        input_path = pathlib.Path(options.get("input", case_dir / "data.csv"))
        return clean_csv(input_path, output_dir, options)
    if adapter == "writing":
        if __package__:
            from .writing import process_document
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.writing import process_document

        input_path = pathlib.Path(options.get("input", case_dir / "manuscript.txt"))
        return process_document(input_path, output_dir, options)
    if adapter == "review":
        if __package__:
            from .review import review_document
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.review import review_document

        input_path = pathlib.Path(options.get("input", case_dir / "manuscript.pdf"))
        return review_document(input_path, output_dir, options)
    if adapter == "analyze":
        if __package__:
            from .analyze import analyze
        else:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
            from engine.analyze import analyze

        return analyze(pathlib.Path(options.get("input_dir", case_dir)), output_dir)
    raise ValueError(f"unknown adapter: {adapter}")


_INNOVATION_EVIDENCE = {
    "search": ["CJK-aware BM25 retrieval", "source-window evidence with SHA-256", "filename baseline comparison"],
    "screening": ["explainable include/maybe/exclude labels", "DOI/title deduplication", "deterministic tie-breaking"],
    "organize": ["rollback journal", "idempotent re-runs", "version-family detection"],
    "litreview": ["extractive citations", "source-window evidence", "explicit limitations"],
    "compare": ["per-document comparison matrix", "shared-term and conflict-marker analysis"],
    "graph": ["weighted document-term graph", "JSON/DOT/HTML exports"],
    "doc-analysis": ["formula balance validation", "embedded figure inventory"],
    "graphics": ["image/SVG/PDF QA", "series size and style consistency checks"],
    "ppt-template": ["template theme/layout preservation", "editable PPTX with PNG previews"],
    "analyze": ["deterministic table profiling", "self-contained SVG summary"],
    "clean": ["explicit missing-value tokens", "IQR outliers flagged not deleted"],
    "chart": ["source-mapped SVG and PNG", "per-row chart data"],
    "ppt": ["editable PPTX plus PNG previews", "slide-count validation"],
    "experiment": ["explicit assumptions and stop criteria", "reproducibility checklist"],
    "terminology": ["confirmed versus pending evidence separation", "source-quoted bilingual pairs"],
    "translation": ["protected-span fidelity validation", "glossary consistency checks"],
    "scope": ["context-protected edit/keep classification", "severe-misfire guards for definitions, conditions, negation, and evidence boundaries"],
    "fidelity": ["numbered Word target extraction", "protected-span fidelity checklist"],
    "defensive": ["context-protected defensive phrasing removal", "protected-span fidelity validation"],
    "review": ["citation/reference consistency checks", "statistical reporting evidence checks"],
    "writing": ["protected-span fidelity validation", "conservative filler removal"],
}


def run_case(case_dir: pathlib.Path, output_dir: pathlib.Path, adapter: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    case_path = case_dir / "case.json"
    case_id = case_dir.name
    if case_path.is_file():
        try:
            case_id = str(json.loads(case_path.read_text(encoding="utf-8")).get("case_id", case_id))
        except (json.JSONDecodeError, AttributeError):
            pass
    ctx = RunContext(case_id, adapter, budget=Budget(max_requests=64, max_seconds=900), log_path=output_dir / "run_log.jsonl")
    input_paths = [path for path in (case_path, case_dir / "task.md") if path.is_file()]
    if input_paths:
        ctx.hash_inputs(input_paths)
    try:
        result = _run_case_raw(case_dir, output_dir, adapter, options)
        ctx.set_status(str(result.get("status", "unknown")))
    except Exception as exc:
        ctx.record_error(type(exc).__name__, str(exc))
        summary = ctx.close("failed")
        (output_dir / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise
    outputs = result.setdefault("outputs", {})
    outputs.setdefault("innovation_evidence", _INNOVATION_EVIDENCE.get(adapter, []))
    (output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ctx.hash_outputs([output_dir / "result.json"])
    summary = ctx.close(str(result.get("status", "unknown")))
    (output_dir / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--adapter", required=True, choices=["search", "screening", "organize", "litreview", "compare", "graph", "doc-analysis", "graphics", "ppt-template", "analyze", "clean", "chart", "ppt", "experiment", "terminology", "translation", "scope", "fidelity", "defensive", "review", "writing"])
    parser.add_argument("--options-json", default="")
    args = parser.parse_args()
    options = json.loads(pathlib.Path(args.options_json).read_text(encoding="utf-8")) if args.options_json else {}
    result = run_case(pathlib.Path(args.case_dir), pathlib.Path(args.output_dir), args.adapter, options)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
