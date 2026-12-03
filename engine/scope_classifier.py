"""Context-aware edit/keep classifier for academic writing candidates."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .report import render_report

_EDIT_PATTERNS = [
    r"\bvery\s+", r"\breally\s+", r"\bquite\s+", r"\brather\s+", r"\bsomewhat\s+", r"\brelatively\s+",
    r"\bpossibly\s+", r"\bperhaps\s+", r"\bmaybe\s+", r"\bpotentially\s+", r"\bgenerally\s+", r"\btypically\s+",
    r"\bit seems that\s+", r"\bit appears that\s+", r"\bto some extent\s+", r"\bin some sense\s+",
    r"\bit is important to note that\s+", r"\bit should be noted that\s+",
]
_PROTECTED_PATTERNS = [
    ("definition", r"\b(is defined as|refers to|we define|definition|denotes)\b"),
    ("method_step", r"\b(step\s*\d+|first,|second,|then,|next,|finally,|procedure|protocol)\b"),
    ("condition", r"\b(if|only if|unless|provided that|in the case of|under the condition)\b"),
    ("negation_scope", r"\b(no|not|never|none|without|except)\b"),
    ("evidence_boundary", r"\b(suggest|evidence|consistent with|associated with|may reflect|cannot exclude)\b"),
]


def classify_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    text = str(candidate.get("text") or candidate.get("candidate") or "")
    context = str(candidate.get("context") or "")
    combined = f"{context}\n{text}"
    edit_hits = [pattern for pattern in _EDIT_PATTERNS if re.search(pattern, combined, flags=re.I)]
    protected = [(name, pattern) for name, pattern in _PROTECTED_PATTERNS if re.search(pattern, combined, flags=re.I)]
    if protected:
        label = "keep"
        reason = "protected academic function: " + ", ".join(name for name, _ in protected)
        confidence = 0.9
    elif edit_hits:
        label = "edit"
        reason = "editing target found without protected function"
        confidence = 0.75
    else:
        label = "keep"
        reason = "no calibrated editing target found"
        confidence = 0.6
    return {
        "candidate_id": candidate.get("id", ""),
        "label": label,
        "reason": reason,
        "confidence": confidence,
        "edit_patterns": edit_hits,
        "protected_functions": [name for name, _ in protected],
        "evidence": text,
    }


def classify_case(case_dir: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    case_path = case_dir / "case.json"
    data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.is_file() else {}
    candidates = data.get("candidates") or data.get("items") or []
    rows = [classify_candidate(item) for item in candidates]
    atomic_write_json(output_dir / "scope_decisions.json", {"decisions": rows})
    result = build_result(
        case_id=str(data.get("case_id", case_dir.name)),
        status="success" if candidates else "partial",
        outputs={"decisions_path": "scope_decisions.json", "decisions": rows},
        evidence=[{"path": "case.json", "quote": row["evidence"], "candidate_id": row["candidate_id"]} for row in rows],
        uncertainty=[] if candidates else ["no candidates found"],
        metrics={"candidates": len(rows), "edit": sum(row["label"] == "edit" for row in rows), "keep": sum(row["label"] == "keep" for row in rows)},
    )
    validate_result(result, required_outputs=("decisions_path", "decisions"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = classify_case(pathlib.Path(args.case_dir), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
