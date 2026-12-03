import json
import pathlib

from engine.experiment import generate_plan


def test_generate_experiment_plan(tmp_path: pathlib.Path):
    case = tmp_path / "case"
    case.mkdir()
    (case / "case.json").write_text(json.dumps({"case_id": "exp1", "question": "Does treatment improve yield?", "independent_variables": ["treatment"], "dependent_variables": ["yield"]}), encoding="utf-8")
    result = generate_plan(case, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["steps"] >= 5
    assert (tmp_path / "out" / "experiment_plan.md").is_file()
    assert "hypothesis" in result["outputs"]["plan"]
