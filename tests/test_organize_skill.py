import pathlib

from engine.organize_skill import run


def test_organize_skill_end_to_end(tmp_path: pathlib.Path):
    src = tmp_path / "library"
    out = tmp_path / "organized"
    src.mkdir()
    (src / "paper.txt").write_text("A 2025 study on retrieval", encoding="utf-8")
    (src / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    result = run(src, out)
    assert result["status"] == "success"
    assert result["metrics"]["applied"] == 2
    assert (out / "result.json").is_file()
    assert (out / "report.html").is_file()
    assert list((out / "notes").glob("*.txt"))
    assert list((out / "data").glob("*.csv"))
