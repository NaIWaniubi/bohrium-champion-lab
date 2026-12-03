"""Evidence-grounded academic review checks with source locations."""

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


def _line_number(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _issue(issue_id: str, kind: str, severity: str, message: str, evidence: str, suggestion: str, line: int | None = None) -> dict[str, Any]:
    return {
        "issue_id": issue_id,
        "kind": kind,
        "severity": severity,
        "message": message,
        "evidence": evidence,
        "suggestion": suggestion,
        "line": line,
        "status": "needs_review",
    }


def review_document(path: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        doc = extract_text(path, ocr=True)
        text = doc["text"]
    except ExtractionError as exc:
        result = build_result(
            case_id=path.stem,
            status="failed",
            outputs={"issues": [], "checks": []},
            uncertainty=[str(exc)],
            metrics={"issues": 0, "checks": 0},
        )
        atomic_write_json(output_dir / "result.json", result)
        return result

    issues: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []

    cited: set[int] = set()
    body_text = re.split(r"(?im)^\s*references\s*$", text, maxsplit=1)[0]
    for citation_match in re.finditer(r"\[(\d+(?:\s*[-,–]\s*\d+)*)\]", body_text):
        for number_match in re.finditer(r"\d+", citation_match.group(1)):
            cited.add(int(number_match.group(0)))
    refs = {int(match.group(1)) for match in re.finditer(r"(?m)^\s*\[(\d+)\]", text)}
    missing_refs = sorted(cited - refs)
    uncited_refs = sorted(refs - cited)
    if missing_refs:
        issues.append(_issue("CIT-001", "citation", "high", f"cited references missing from list: {missing_refs}", str(missing_refs), "Add the missing entries or correct the citation markers."))
    if uncited_refs:
        issues.append(_issue("CIT-002", "citation", "medium", f"reference entries not cited: {uncited_refs}", str(uncited_refs), "Cite relevant entries or remove unused references."))
    checks.append({"check": "citation_reference_consistency", "cited": sorted(cited), "listed": sorted(refs), "missing": missing_refs, "uncited": uncited_refs})

    p_values = list(re.finditer(r"\bp\s*(?:=|<|>|≤|≥)\s*0?\.\d+|\bp\s*=\s*\d+(?:\.\d+)?[eE][+-]?\d+", text, flags=re.I))
    for index, match in enumerate(p_values, start=1):
        window = text[max(0, match.start() - 500) : match.end() + 500]
        has_test = bool(re.search(r"\b(t(?:-test)?|anova|chi-?square|mann-?whitney|wilcoxon|regression|fisher|effect size|cohen|odds ratio|hazard ratio|confidence interval)\b", window, flags=re.I))
        has_n = bool(re.search(r"\bn\s*=\s*\d+|\bparticipants?\s+\d+|\bsample size\s+\d+", window, flags=re.I))
        if not has_test or not has_n:
            issues.append(_issue(f"STAT-{index:03d}", "statistics", "medium", "p-value reported without nearby test identification or sample size", match.group(0), "Report the statistical test, sample size, effect size, and confidence interval.", _line_number(text, match.start())))
    checks.append({"check": "p_value_reporting", "p_values": len(p_values)})

    for index, match in enumerate(re.finditer(r"\b(?:significant(?:ly)?|significance)\b", text, flags=re.I), start=1):
        window = text[max(0, match.start() - 350) : match.end() + 350]
        if not re.search(r"\bp\s*(?:=|<|>|≤|≥)|confidence interval|effect size", window, flags=re.I):
            issues.append(_issue(f"STAT-S{index:03d}", "statistics", "medium", "significance claim lacks nearby quantitative support", match.group(0), "Add the exact p-value, effect size, and confidence interval.", _line_number(text, match.start())))

    for index, match in enumerate(re.finditer(r"\b\d+(?:\.\d+)?\s*%", text), start=1):
        window = text[max(0, match.start() - 350) : match.end() + 350]
        if not re.search(r"\bn\s*=\s*\d+|\bof\s+\d+|\bdenominator\b|\bparticipants?\s+\d+", window, flags=re.I):
            issues.append(_issue(f"STAT-P{index:03d}", "statistics", "low", "percentage reported without a nearby denominator", match.group(0), "State the numerator and denominator or sample size.", _line_number(text, match.start())))

    methods_terms = {
        "study_design": r"\b(randomized|randomised|cohort|cross-sectional|case-control|trial|qualitative|quantitative|mixed.method)\b",
        "sample": r"\b(participants?|subjects?|sample size|n\s*=|recruitment|inclusion|exclusion)\b",
        "ethics": r"\b(ethics|informed consent|IRB|approval)\b",
        "data_availability": r"\b(data availability|code availability|repository|supplementary)\b",
    }
    for name, pattern in methods_terms.items():
        found = bool(re.search(pattern, text, flags=re.I))
        checks.append({"check": name, "present": found})
        if not found:
            issues.append(_issue(f"METH-{name.upper()}", "methods", "medium", f"expected reporting element not found: {name}", "", "Verify whether this element is required and add it if applicable."))

    report = ["# Academic Review Report", "", f"Source: {path.name}", "", f"Issues: {len(issues)}", ""]
    for issue in issues:
        report += [f"## {issue['issue_id']} — {issue['severity']} — {issue['kind']}", "", issue["message"], "", f"Evidence: `{issue['evidence']}`", "", f"Suggestion: {issue['suggestion']}", ""]
    (output_dir / "review.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    atomic_write_json(output_dir / "review.json", {"issues": issues, "checks": checks})

    result = build_result(
        case_id=path.stem,
        status="success" if path.is_file() else "failed",
        outputs={"review_path": "review.md", "issues": issues, "checks": checks},
        evidence=[{"path": path.name, "quote": issue["evidence"]} for issue in issues if issue["evidence"]]
        + [{"path": path.name, "quote": f"check:{check['check']}"} for check in checks],
        uncertainty=[issue["message"] for issue in issues if issue["severity"] == "high"],
        metrics={"issues": len(issues), "high": sum(issue["severity"] == "high" for issue in issues), "medium": sum(issue["severity"] == "medium" for issue in issues), "low": sum(issue["severity"] == "low" for issue in issues), "checks": len(checks)},
    )
    validate_result(result, required_outputs=("review_path", "issues", "checks"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = review_document(pathlib.Path(args.input), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
