"""Deterministic fidelity, claim-strength, and severe-misfire checks for rewrites."""

from __future__ import annotations

import re
from typing import Any

from .writing import protected_spans

_CAUSAL_OR_UNIVERSAL = re.compile(
    r"\b(proves?|proven|causes?|caused|leads? to|results? in|always|never|all|every|universally|definitively|conclusively)\b",
    flags=re.I,
)
_COMPLETED_RESEARCH = re.compile(r"\b(demonstrated|showed|confirmed|established|found that|we show|we found)\b", flags=re.I)
_PLAN_OR_EXAMPLE = re.compile(
    r"\b(plan to|planned|will|propose|aim to|intend to|future work|constructed example|illustrative example|hypothetical|for example)\b",
    flags=re.I,
)
_EVIDENCE_BOUNDARY = re.compile(r"\b(suggest|suggests|may reflect|consistent with|associated with|cannot exclude|might)\b", flags=re.I)
_PROTECTED_FUNCTION = re.compile(
    r"\b(defined as|refers to|we define|definition|denotes|only if|unless|provided that|without|except|no|not|never)\b",
    flags=re.I,
)
_CITATION = re.compile(r"\[[0-9,\-–\s]+\]|\([A-Z][A-Za-z-]+(?:\s+et al\.)?,?\s+\d{4}\)")


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+|\n+", text) if part.strip()]


def analyze_rewrite(original: str, rewritten: str, context: str = "") -> dict[str, Any]:
    before_spans = protected_spans(original)
    after_spans = protected_spans(rewritten)
    before_citations = [match.group(0) for match in _CITATION.finditer(original)]
    after_citations = [match.group(0) for match in _CITATION.finditer(rewritten)]
    added_claims = sorted({match.group(0).lower() for match in _CAUSAL_OR_UNIVERSAL.finditer(rewritten)} - {match.group(0).lower() for match in _CAUSAL_OR_UNIVERSAL.finditer(original)})
    added_completed = sorted({match.group(0).lower() for match in _COMPLETED_RESEARCH.finditer(rewritten)} - {match.group(0).lower() for match in _COMPLETED_RESEARCH.finditer(original)})
    lost_plan_example = bool(_PLAN_OR_EXAMPLE.search(original)) and not bool(_PLAN_OR_EXAMPLE.search(rewritten))
    lost_evidence_boundary = bool(_EVIDENCE_BOUNDARY.search(original)) and not bool(_EVIDENCE_BOUNDARY.search(rewritten))
    protected_original = bool(_PROTECTED_FUNCTION.search(original))
    protected_removed = protected_original and not bool(_PROTECTED_FUNCTION.search(rewritten))

    issues: list[dict[str, Any]] = []
    if before_spans != after_spans:
        issues.append({"code": "PROTECTED_SPAN_MISMATCH", "severity": "critical", "message": "protected spans changed or reordered", "before": before_spans, "after": after_spans})
    if before_citations != after_citations:
        issues.append({"code": "CITATION_MISMATCH", "severity": "critical", "message": "citation markers changed, dropped, or reordered", "before": before_citations, "after": after_citations})
    if added_claims:
        issues.append({"code": "CLAIM_STRENGTH_INCREASED", "severity": "critical", "message": "new causal/universal wording not present in source", "terms": added_claims})
    if added_completed:
        issues.append({"code": "RESEARCH_STATUS_INCREASED", "severity": "critical", "message": "new completed-research wording not present in source", "terms": added_completed})
    if lost_plan_example:
        issues.append({"code": "PLAN_OR_EXAMPLE_LOST", "severity": "critical", "message": "plan/example status marker was lost"})
    if lost_evidence_boundary:
        issues.append({"code": "EVIDENCE_BOUNDARY_LOST", "severity": "major", "message": "evidence boundary or hedging function was lost"})
    if protected_removed:
        issues.append({"code": "PROTECTED_FUNCTION_REMOVED", "severity": "major", "message": "definition/condition/negation function was removed"})

    return {
        "ok": not any(issue["severity"] in {"critical", "major"} for issue in issues),
        "issues": issues,
        "before_spans": before_spans,
        "after_spans": after_spans,
        "before_citations": before_citations,
        "after_citations": after_citations,
        "added_claims": added_claims,
        "added_completed": added_completed,
        "lost_plan_example": lost_plan_example,
        "lost_evidence_boundary": lost_evidence_boundary,
        "protected_removed": protected_removed,
        "context_chars": len(context),
    }
