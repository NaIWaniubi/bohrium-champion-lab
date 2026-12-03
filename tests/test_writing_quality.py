from engine.writing_quality import analyze_rewrite


def test_analyze_rewrite_detects_claim_strength_increase():
    original = "The results suggest a possible association."
    rewritten = "The results prove a causal association."
    report = analyze_rewrite(original, rewritten)
    assert report["ok"] is False
    codes = {issue["code"] for issue in report["issues"]}
    assert "CLAIM_STRENGTH_INCREASED" in codes
    assert "EVIDENCE_BOUNDARY_LOST" in codes


def test_analyze_rewrite_detects_research_status_increase():
    original = "We plan to construct an illustrative example."
    rewritten = "We demonstrated the result."
    report = analyze_rewrite(original, rewritten)
    assert report["ok"] is False
    codes = {issue["code"] for issue in report["issues"]}
    assert "RESEARCH_STATUS_INCREASED" in codes
    assert "PLAN_OR_EXAMPLE_LOST" in codes


def test_analyze_rewrite_accepts_faithful_cleanup():
    original = "It is important to note that the model improved accuracy by 50% [1]."
    rewritten = "The model improved accuracy by 50% [1]."
    report = analyze_rewrite(original, rewritten)
    assert report["ok"] is True
    assert report["issues"] == []
