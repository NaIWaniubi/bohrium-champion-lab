import json
import pathlib

from engine.search_skill import run


def test_search_skill_end_to_end(tmp_path: pathlib.Path):
    src = tmp_path / "corpus"
    out = tmp_path / "out"
    src.mkdir()
    (src / "quantum.txt").write_text("quantum retrieval evidence with source tracing", encoding="utf-8")
    (src / "cooking.txt").write_text("tomato pasta recipe", encoding="utf-8")
    queries = tmp_path / "queries.json"
    queries.write_text(
        json.dumps([{"id": "q1", "question": "quantum retrieval", "relevant_paths": ["quantum.txt"]}]),
        encoding="utf-8",
    )
    result = run(src, out, queries)
    assert result["status"] == "success"
    assert result["metrics"]["documents"] == 2
    assert result["metrics"]["benchmark"]["precision_at_k"] >= 0.5
    assert (out / "result.json").is_file()
    assert (out / "report.html").is_file()
    assert "quantum" in (out / "report.html").read_text(encoding="utf-8")
