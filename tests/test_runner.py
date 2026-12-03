import json
import pathlib

from engine.runner import run_case


def test_run_case_search(tmp_path: pathlib.Path):
    case = tmp_path / "case"
    case.mkdir()
    (case / "case.json").write_text(json.dumps({"case_id": "c1"}), encoding="utf-8")
    (case / "task.md").write_text("Find quantum evidence", encoding="utf-8")
    (case / "paper.txt").write_text("quantum evidence for retrieval", encoding="utf-8")
    queries = tmp_path / "queries.json"
    queries.write_text(json.dumps([{"id": "q1", "question": "quantum", "relevant_paths": ["paper.txt"]}]), encoding="utf-8")
    result = run_case(case, tmp_path / "out", "search", {"queries_json": str(queries)})
    assert result["status"] == "success"
    assert result["metrics"]["documents"] == 1
