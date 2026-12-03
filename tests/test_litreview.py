import pathlib

from engine.litreview import generate_review


def test_generate_review_has_citations(tmp_path: pathlib.Path):
    src = tmp_path / "papers"
    out = tmp_path / "out"
    src.mkdir()
    (src / "paper.txt").write_text(
        "Quantum retrieval improves evidence tracing in scientific document libraries. "
        "The method combines lexical ranking with source windows and auditable hashes.",
        encoding="utf-8",
    )
    result = generate_review(src, out, ["quantum retrieval evidence"])
    assert result["status"] == "success"
    assert result["metrics"]["citations"] >= 1
    review = (out / "review.md").read_text(encoding="utf-8")
    assert "Quantum retrieval" in review
    assert "C1-1" in review
    assert (out / "result.json").is_file()
