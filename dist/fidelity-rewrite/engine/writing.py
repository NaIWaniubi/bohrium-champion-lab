"""Conservative academic writing cleanup with protected-span fidelity checks."""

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

_FILLER_PATTERNS = [
    (r"\bIt is important to note that\s+", ""),
    (r"\bIt should be noted that\s+", ""),
    (r"\bIt is worth noting that\s+", ""),
    (r"\bNeedless to say,?\s+", ""),
    (r"\bAs a matter of fact,?\s+", ""),
    (r"\bin order to\b", "to"),
    (r"\bdue to the fact that\b", "because"),
    (r"\bat this point in time\b", "now"),
    (r"\bin the event that\b", "if"),
    (r"\bfor the purpose of\b", "for"),
]
_DEFENSIVE_PATTERNS = [
    r"\bvery\s+", r"\breally\s+", r"\bquite\s+", r"\brather\s+", r"\bsomewhat\s+", r"\brelatively\s+",
    r"\bpossibly\s+", r"\bperhaps\s+", r"\bmaybe\s+", r"\bpotentially\s+", r"\bgenerally\s+", r"\btypically\s+",
    r"\bit seems that\s+", r"\bit appears that\s+", r"\bto some extent\s+", r"\bin some sense\s+",
]
_PROTECTED = re.compile(
    r"\[[0-9,\-–\s]+\]|\([A-Z][A-Za-z-]+(?:\s+et al\.)?,?\s+\d{4}\)|"
    r"\b\d+(?:\.\d+)?\s*%|\bp\s*(?:=|<|>|≤|≥)\s*\d+(?:\.\d+)?|"
    r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b|\b[A-Z]{2,}[A-Za-z0-9-]*\b|"
    r"\$[^$]+\$|\\\[[^\]]+\\\]|\\\([^)]+\\\)"
)


def protected_spans(text: str) -> list[str]:
    return [match.group(0) for match in _PROTECTED.finditer(text)]


def defensive_scan(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pattern in _DEFENSIVE_PATTERNS:
        for match in re.finditer(pattern, text, flags=re.I):
            rows.append({"phrase": match.group(0), "start": match.start(), "end": match.end(), "line": text.count("\n", 0, match.start()) + 1})
    return sorted(rows, key=lambda row: row["start"])


def rewrite_text(text: str, mode: str = "defensive") -> tuple[str, list[dict[str, Any]]]:
    if mode not in {"defensive", "fidelity"}:
        raise ValueError("mode must be defensive or fidelity")
    changes: list[dict[str, Any]] = []
    output = text
    for pattern, replacement in _FILLER_PATTERNS:
        for match in list(re.finditer(pattern, output, flags=re.I)):
            changes.append({"operation": "remove_filler", "before": match.group(0), "after": replacement, "start": match.start()})
        output = re.sub(pattern, replacement, output, flags=re.I)
    if mode == "defensive":
        for match in defensive_scan(output):
            changes.append({"operation": "review_defensive", "phrase": match["phrase"], "start": match["start"], "line": match["line"]})
    output = re.sub(r"[ \t]+\n", "\n", output)
    output = re.sub(r"\n{3,}", "\n\n", output)
    return output.strip() + "\n", changes


def process_document(path: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        doc = extract_text(path, ocr=False)
        before = doc["text"]
    except ExtractionError as exc:
        result = build_result(case_id=path.stem, status="failed", outputs={"rewritten": "", "changes": []}, uncertainty=[str(exc)], metrics={"changes": 0})
        atomic_write_json(output_dir / "result.json", result)
        return result
    mode = str(options.get("mode", "defensive"))
    after, changes = rewrite_text(before, mode)
    before_protected = protected_spans(before)
    after_protected = protected_spans(after)
    fidelity_ok = before_protected == after_protected
    scan = defensive_scan(before)
    (output_dir / "rewritten.md").write_text(after, encoding="utf-8")
    report = {
        "mode": mode,
        "fidelity_ok": fidelity_ok,
        "protected_spans_before": before_protected,
        "protected_spans_after": after_protected,
        "defensive_phrases": scan,
        "changes": changes,
        "before_chars": len(before),
        "after_chars": len(after),
    }
    atomic_write_json(output_dir / "writing_report.json", report)
    result = build_result(
        case_id=path.stem,
        status="success" if fidelity_ok else "partial",
        outputs={"rewritten_path": "rewritten.md", "rewritten": after, "changes": changes, "fidelity": report},
        evidence=[{"path": path.name, "quote": span} for span in before_protected]
        + [{"path": path.name, "quote": f"protected_span_fidelity:{fidelity_ok}"}],
        uncertainty=[] if fidelity_ok else ["protected spans changed; manual review required"],
        metrics={"changes": len(changes), "defensive_phrases": len(scan), "protected_spans": len(before_protected), "fidelity_ok": fidelity_ok, "before_chars": len(before), "after_chars": len(after)},
    )
    validate_result(result, required_outputs=("rewritten_path", "rewritten", "changes", "fidelity"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--mode", choices=["defensive", "fidelity"], default="defensive")
    args = parser.parse_args()
    result = process_document(pathlib.Path(args.input), pathlib.Path(args.output_dir), {"mode": args.mode})
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
