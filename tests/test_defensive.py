import pathlib

from engine.defensive import process


def test_defensive_removal_preserves_protected_context(tmp_path: pathlib.Path):
    source = tmp_path / "paper.txt"
    source.write_text(
        "It is important to note that the model improved accuracy by 50% [1]. "
        "The method is defined as a very conservative procedure. "
        "If the sample is possibly contaminated, the result must be discarded.",
        encoding="utf-8",
    )
    result = process(source, tmp_path / "out", "removal")
    assert result["status"] == "success"
    rewritten = (tmp_path / "out" / "rewritten.md").read_text(encoding="utf-8")
    assert "It is important to note" not in rewritten
    assert "very conservative" in rewritten
    assert "possibly contaminated" in rewritten
    assert "50%" in rewritten and "[1]" in rewritten
