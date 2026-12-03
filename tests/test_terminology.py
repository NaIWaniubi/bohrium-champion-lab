import pathlib

from engine.terminology import build_terminology


def test_build_terminology_from_bilingual_parentheticals(tmp_path: pathlib.Path):
    src = tmp_path / "docs"
    src.mkdir()
    (src / "paper.txt").write_text("Machine Learning (机器学习) improves retrieval. Retrieval (检索) is important.", encoding="utf-8")
    result = build_terminology(src, tmp_path / "out")
    assert result["status"] in {"success", "partial"}
    assert result["metrics"]["confirmed"] >= 2
    assert (tmp_path / "out" / "terminology.csv").is_file()
    assert (tmp_path / "out" / "pending_evidence.csv").is_file()
