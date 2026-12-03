import pathlib

from engine.analyze import analyze


def test_analyze_csv(tmp_path: pathlib.Path):
    src = tmp_path / "data"
    out = tmp_path / "out"
    src.mkdir()
    (src / "results.csv").write_text("group,value\na,1\nb,2\na,3\n", encoding="utf-8")
    result = analyze(src, out)
    assert result["status"] == "success"
    assert result["metrics"]["tables"] == 1
    assert result["metrics"]["rows"] == 3
    assert (out / "means.svg").is_file()
    assert "value" in (out / "report.md").read_text(encoding="utf-8")
