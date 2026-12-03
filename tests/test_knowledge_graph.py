import pathlib

from engine.knowledge_graph import build_graph


def test_build_graph_links_documents_and_terms(tmp_path: pathlib.Path):
    src = tmp_path / "papers"
    src.mkdir()
    (src / "a.txt").write_text("quantum retrieval evidence tracing", encoding="utf-8")
    (src / "b.txt").write_text("quantum retrieval screening", encoding="utf-8")
    result = build_graph(src, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["documents"] == 2
    assert result["metrics"]["terms"] >= 2
    assert (tmp_path / "out" / "graph.dot").is_file()
    assert (tmp_path / "out" / "graph.html").is_file()
