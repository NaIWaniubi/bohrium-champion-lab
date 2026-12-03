import pathlib

from engine.review import review_document


def test_review_detects_citation_and_statistics_issues(tmp_path: pathlib.Path):
    manuscript = tmp_path / "paper.txt"
    manuscript.write_text(
        "Abstract\nThis is a significant result with p = 0.03 and 50% improvement.\n\n[1] Cited source\n\nReferences\n[1] Cited source\n[2] Unused source\n",
        encoding="utf-8",
    )
    result = review_document(manuscript, tmp_path / "out")
    assert result["status"] == "success"
    kinds = {issue["kind"] for issue in result["outputs"]["issues"]}
    assert "citation" in kinds
    assert "statistics" in kinds
    assert (tmp_path / "out" / "review.md").is_file()
