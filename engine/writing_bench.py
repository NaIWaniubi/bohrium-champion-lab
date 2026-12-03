"""Local A/B calibration proxy for writing Skills; not an official score."""

from __future__ import annotations

import json
import pathlib
import re
from typing import Any

from .defensive import analyze as analyze_defensive
from .scope_classifier import classify_candidate
from .terminology import extract_terms
from .writing_quality import analyze_rewrite

_NAIVE_PATTERNS = [
    r"\bvery\s+", r"\breally\s+", r"\bquite\s+", r"\brather\s+", r"\bsomewhat\s+", r"\brelatively\s+",
    r"\bpossibly\s+", r"\bperhaps\s+", r"\bmaybe\s+", r"\bpotentially\s+", r"\bgenerally\s+", r"\btypically\s+",
    r"\bit seems that\s+", r"\bit appears that\s+", r"\bto some extent\s+", r"\bin some sense\s+",
    r"\bit is important to note that\s+", r"\bit should be noted that\s+",
]


def _naive_defensive(text: str) -> str:
    out = text
    for pattern in _NAIVE_PATTERNS:
        out = re.sub(pattern, "", out, flags=re.I)
    return out


def _naive_scope(candidate: dict[str, Any]) -> str:
    text = f"{candidate.get('context','')} {candidate.get('text','')}"
    return "edit" if any(re.search(pattern, text, flags=re.I) for pattern in _NAIVE_PATTERNS) else "keep"


def _naive_terminology(text: str) -> list[dict[str, Any]]:
    return [{"en": match.group(0), "zh": "", "status": "needs_translation"} for match in re.finditer(r"\b[A-Z][A-Za-z0-9-]{3,}\b", text)]


def _defensive_metrics(text: str, expected_remove: list[str], expected_keep: list[str], rewritten: str) -> dict[str, Any]:
    removed = [phrase for phrase in expected_remove if phrase.lower() not in rewritten.lower()]
    kept = [phrase for phrase in expected_keep if phrase.lower() in rewritten.lower()]
    return {
        "removal_recall": len(removed) / len(expected_remove) if expected_remove else 1.0,
        "protected_keep_rate": len(kept) / len(expected_keep) if expected_keep else 1.0,
        "protected_spans_preserved": all(phrase.lower() in rewritten.lower() for phrase in expected_keep),
    }


def run_suite(cases_path: pathlib.Path) -> dict[str, Any]:
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    rows: list[dict[str, Any]] = []
    for case in cases:
        kind = case["kind"]
        baseline: dict[str, Any]
        skill: dict[str, Any]
        if kind == "defensive":
            text = case["text"]
            baseline = _defensive_metrics(text, case["expected_remove"], case["expected_keep"], _naive_defensive(text))
            report = analyze_defensive(text, "removal")
            skill = _defensive_metrics(text, case["expected_remove"], case["expected_keep"], report["rewritten"])
            skill["fidelity_ok"] = report["fidelity_ok"]
        elif kind == "scope":
            candidates = case["candidates"]
            expected = {item["id"]: item["expected"] for item in candidates}
            baseline_labels = {item["id"]: _naive_scope(item) for item in candidates}
            skill_labels = {item["id"]: classify_candidate(item)["label"] for item in candidates}
            def accuracy(labels: dict[str, str]) -> float:
                return sum(labels[key] == expected[key] for key in expected) / len(expected) if expected else 0.0
            def protected_fp(labels: dict[str, str]) -> int:
                return sum(labels[item["id"]] == "edit" for item in candidates if item["expected"] == "keep")
            baseline = {"accuracy": accuracy(baseline_labels), "protected_false_positives": protected_fp(baseline_labels)}
            skill = {"accuracy": accuracy(skill_labels), "protected_false_positives": protected_fp(skill_labels)}
        elif kind == "fidelity":
            pairs = case["pairs"]
            baseline_results = [analyze_rewrite(pair["original"], pair["original"])["ok"] for pair in pairs]
            skill_results = [analyze_rewrite(pair["original"], pair["rewritten"])["ok"] for pair in pairs]
            baseline = {"quality_pass_rate": sum(baseline_results) / len(baseline_results) if baseline_results else 0.0}
            skill = {"quality_pass_rate": sum(skill_results) / len(skill_results) if skill_results else 0.0}
        elif kind == "terminology":
            text = case["text"]
            expected = {(item["en"].lower(), item["zh"]) for item in case["expected"]}
            baseline_rows = _naive_terminology(text)
            skill_rows, _pending = extract_terms(text, "fixture")
            def precision(rows: list[dict[str, Any]]) -> float:
                return sum((row["en"].lower(), row.get("zh", "")) in expected for row in rows) / len(rows) if rows else 0.0
            def recall(rows: list[dict[str, Any]]) -> float:
                return len({(row["en"].lower(), row.get("zh", "")) for row in rows} & expected) / len(expected) if expected else 0.0
            baseline = {"precision": precision(baseline_rows), "recall": recall(baseline_rows)}
            skill = {"precision": precision(skill_rows), "recall": recall(skill_rows)}
        else:
            raise ValueError(f"unknown case kind: {kind}")
        rows.append({"case_id": case["id"], "kind": kind, "baseline": baseline, "skill": skill})
    return {"note": "Local calibration proxy only; not the organizer's official R/V/S/T score.", "cases": rows}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = run_suite(pathlib.Path(args.cases))
    pathlib.Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
