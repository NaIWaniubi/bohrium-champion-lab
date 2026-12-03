import pathlib

from engine.compare import compare


def test_compare_multiple_documents(tmp_path: pathlib.Path):
    src = tmp_path / "papers"
    src.mkdir()
    (src / "a.txt").write_text("Quantum retrieval improves evidence tracing in document libraries.", encoding="utf-8")
    (src / "b.txt").write_text("Quantum retrieval reduces manual screening time for research teams.", encoding="utf-8")
    result = compare(src, tmp_path / "out", ["quantum retrieval"])
    assert result["status"] == "success"
    assert result["metrics"]["documents"] == 2
    assert len(result["outputs"]["matrix"][0]["documents"]) == 2
    assert (tmp_path / "out" / "comparison.md").is_file()
