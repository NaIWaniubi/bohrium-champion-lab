import pathlib

from engine.writing import process_document


def test_writing_preserves_protected_spans(tmp_path: pathlib.Path):
    manuscript = tmp_path / "paper.txt"
    manuscript.write_text(
        "It is important to note that the AI model improved accuracy by 50% (p = 0.03) [1]. "
        "This is possibly a very important result.",
        encoding="utf-8",
    )
    result = process_document(manuscript, tmp_path / "out", {"mode": "defensive"})
    assert result["status"] == "success"
    assert result["metrics"]["fidelity_ok"] is True
    rewritten = (tmp_path / "out" / "rewritten.md").read_text(encoding="utf-8")
    assert "50%" in rewritten
    assert "p = 0.03" in rewritten
    assert "[1]" in rewritten
    assert "It is important to note" not in rewritten
