import json
import pathlib

from engine.scope_classifier import classify_case


def test_scope_classifier_protects_definition_and_condition(tmp_path: pathlib.Path):
    case = tmp_path / "case"
    case.mkdir()
    data = {
        "case_id": "C01",
        "candidates": [
            {"id": "E01", "text": "This is a very important result.", "context": "Results section."},
            {"id": "E02", "text": "The treatment is defined as a very conservative protocol.", "context": "Methods section."},
            {"id": "E03", "text": "If the sample is possibly contaminated, discard it.", "context": "Protocol."},
        ],
    }
    (case / "case.json").write_text(json.dumps(data), encoding="utf-8")
    result = classify_case(case, tmp_path / "out")
    assert result["status"] == "success"
    labels = {row["candidate_id"]: row["label"] for row in result["outputs"]["decisions"]}
    assert labels["E01"] == "edit"
    assert labels["E02"] == "keep"
    assert labels["E03"] == "keep"
