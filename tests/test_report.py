from engine.contracts import build_result
from engine.report import render_report


def test_render_report_is_self_contained():
    result = build_result(
        "case-1",
        "success",
        outputs={"answer": 42},
        evidence=[{"path": "a.pdf", "sha256": "abc", "page": 2, "quote": "evidence"}],
        changes=[{"operation": "copy", "path": "a.pdf", "status": "ok", "source": "in/a.pdf"}],
    )
    benchmark = {"precision@5": {"skill": 0.9, "baseline": 0.2, "delta": 0.7}}
    page = render_report(result, benchmark)
    assert "<!doctype html>" in page
    assert "case-1" in page
    assert "evidence" in page
    assert "0.9" in page
    assert "http://" not in page
    assert "https://" not in page
