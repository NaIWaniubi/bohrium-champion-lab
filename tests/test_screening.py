import json
import pathlib

from engine.screening import screen


def test_screening_labels_and_dedup(tmp_path: pathlib.Path):
    case = tmp_path / "case"
    case.mkdir()
    data = {
        "case_id": "c1",
        "question": "quantum retrieval evidence",
        "candidates": [
            {"title": "Quantum retrieval evidence", "abstract": "quantum retrieval with source tracing", "year": 2025, "doi": "10.1/alpha"},
            {"title": "Quantum retrieval evidence preprint", "abstract": "same study", "year": 2024, "doi": "10.1/alpha"},
            {"title": "Cooking pasta", "abstract": "tomato sauce", "year": 2025},
        ],
    }
    (case / "case.json").write_text(json.dumps(data), encoding="utf-8")
    (case / "task.md").write_text("Screen candidates", encoding="utf-8")
    result = screen(case, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["candidates"] == 3
    assert result["metrics"]["duplicates"] == 1
    assert result["outputs"]["records"][0]["label"] == "include"
    assert any(row["label"] == "exclude" for row in result["outputs"]["records"])
