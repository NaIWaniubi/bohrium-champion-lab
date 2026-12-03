"""Context-protected defensive-expression detection and conservative rewriting."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

from .evidence import atomic_write_json
from .extract import ExtractionError, extract_text
from .report import render_report
from .writing import protected_spans
from .writing_quality import analyze_rewrite

_PATTERNS = [
    (r"\bvery\s+", ""),
    (r"\breally\s+", ""),
    (r"\bquite\s+", ""),
    (r"\brather\s+", ""),
    (r"\bsomewhat\s+", ""),
    (r"\brelatively\s+", ""),
    (r"\bpossibly\s+", ""),
    (r"\bperhaps\s+", ""),
    (r"\bmaybe\s+", ""),
    (r"\bpotentially\s+", ""),
    (r"\bgenerally\s+", ""),
    (r"\btypically\s+", ""),
    (r"\bit seems that\s+", ""),
    (r"\bit appears that\s+", ""),
    (r"\bto some extent\s+", ""),
    (r"\bin some sense\s+", ""),
    (r"\bit is important to note that\s+", ""),
    (r"\bit should be noted that\s+", ""),
    (r"\bit is worth noting that\s+", ""),
]
_PROTECTED = [
    ("definition", r"\b(is defined as|refers to|we define|definition|denotes)\b"),
    ("method_step", r"\b(step\s*\d+|first,|second,|then,|next,|finally,|procedure|protocol)\b"),
    ("condition", r"\b(if|only if|unless|provided that|in the case of|under the condition)\b"),
    ("negation_scope", r"\b(no|not|never|none|without|except)\b"),
    ("evidence_boundary", r"\b(suggest|evidence|consistent with|associated with|may reflect|cannot exclude)\b"),
]


def _sentence_bounds(text: str, index: int) -> tuple[int, int]:
    start = max(text.rfind(".", 0, index), text.rfind("!", 0, index), text.rfind("?", 0, index), text.rfind("\n", 0, index)) + 1
    ends = [pos for pos in (text.find(".", index), text.find("!", index), text.find("?", index), text.find("\n", index)) if pos != -1]
    end = min(ends) + 1 if ends else len(text)
    return start, end


def analyze(text: str, mode: str = "removal") -> dict[str, Any]:
    if mode not in {"prevention", "removal"}:
        raise ValueError("mode must be prevention or removal")
    candidates: list[dict[str, Any]] = []
    for pattern, replacement in _PATTERNS:
        for match in re.finditer(pattern, text, flags=re.I):
            start, end = _sentence_bounds(text, match.start())
            sentence = text[start:end].strip()
            protected = [name for name, p in _PROTECTED if re.search(p, sentence, flags=re.I)]
            action = "keep" if protected else ("remove" if mode == "removal" else "review")
            candidates.append(
                {
                    "phrase": match.group(0),
                    "start": match.start(),
                    "end": match.end(),
                    "line": text.count("\n", 0, match.start()) + 1,
                    "sentence": sentence,
                    "protected_functions": protected,
                    "action": action,
                    "replacement": replacement if action == "remove" else match.group(0),
                    "reason": "protected academic function" if protected else "unprotected defensive wording",
                }
            )
    candidates.sort(key=lambda item: item["start"])
    rewritten = text
    for item in reversed(candidates):
        if item["action"] == "remove":
            rewritten = rewritten[: item["start"]] + item["replacement"] + rewritten[item["end"] :]
    rewritten = re.sub(r"[ \t]{2,}", " ", rewritten)
    rewritten = re.sub(r"\s+([,.;:!?])", r"\1", rewritten)
    rewritten = re.sub(r"\n{3,}", "\n\n", rewritten).strip() + "\n"
    before_spans = protected_spans(text)
    after_spans = protected_spans(rewritten)
    quality = analyze_rewrite(text, rewritten)
    fidelity_ok = before_spans == after_spans and quality["ok"]
    return {
        "mode": mode,
        "candidates": candidates,
        "rewritten": rewritten,
        "fidelity_ok": fidelity_ok,
        "quality": quality,
        "protected_spans_before": before_spans,
        "protected_spans_after": after_spans,
        "metrics": {
            "candidates": len(candidates),
            "remove": sum(item["action"] == "remove" for item in candidates),
            "keep": sum(item["action"] == "keep" for item in candidates),
            "review": sum(item["action"] == "review" for item in candidates),
            "fidelity_ok": fidelity_ok,
            "quality_ok": quality["ok"],
        },
    }


def process(source_path: pathlib.Path, output_dir: pathlib.Path, mode: str = "removal") -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        text = extract_text(source_path, ocr=False)["text"]
    except ExtractionError as exc:
        result = {"case_id": source_path.stem, "result": {}, "evidence": [], "status": "failed", "uncertainties": [str(exc)]}
        atomic_write_json(output_dir / "result.json", result)
        return result
    report = analyze(text, mode)
    (output_dir / "rewritten.md").write_text(report["rewritten"], encoding="utf-8")
    atomic_write_json(output_dir / "defensive_report.json", report)
    uncertainties = [] if report["fidelity_ok"] else ["fidelity/quality check failed; manual review required"] + [issue["message"] for issue in report["quality"]["issues"]]
    result = {
        "case_id": source_path.stem,
        "result": {"rewritten": report["rewritten"], "candidates": report["candidates"], "fidelity_ok": report["fidelity_ok"]},
        "outputs": {
            "rewritten_path": "rewritten.md",
            "report_path": "defensive_report.json",
            "rewritten": report["rewritten"],
            "candidates": report["candidates"],
            "fidelity_ok": report["fidelity_ok"],
        },
        "evidence": [{"path": source_path.name, "quote": item["sentence"], "phrase": item["phrase"], "action": item["action"]} for item in report["candidates"]]
        + [{"path": source_path.name, "quote": f"defensive_scan:{len(report['candidates'])}"}],
        "status": "success" if report["fidelity_ok"] else "partial",
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "changes": [{"operation": "remove_defensive", "phrase": item["phrase"], "line": item["line"]} for item in report["candidates"] if item["action"] == "remove"],
        "metrics": report["metrics"],
    }
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--mode", choices=["prevention", "removal"], default="removal")
    args = parser.parse_args()
    result = process(pathlib.Path(args.input), pathlib.Path(args.output_dir), args.mode)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
