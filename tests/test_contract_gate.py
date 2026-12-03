import json
import pathlib

from engine.contract_gate import CONTRACT_SPECS, validate_contract


def test_fidelity_contract_requires_targets_and_evidence(tmp_path: pathlib.Path):
    data = {
        "case_id": "C01",
        "result": [{"id": "E01", "rewritten": "x"}],
        "evidence": [{"path": "manuscript.docx", "quote": "x"}],
        "status": "success",
        "uncertainties": [],
    }
    report = validate_contract(data, CONTRACT_SPECS["fidelity"], expected_ids={"E01", "E02"})
    assert report["ok"] is False
    assert any("E02" in error for error in report["errors"])


def test_success_cannot_carry_uncertainty():
    data = {"case_id": "C01", "result": {}, "evidence": [{"path": "x", "quote": "y"}], "status": "success", "uncertainties": ["missing"]}
    report = validate_contract(data, CONTRACT_SPECS["defensive"])
    assert report["ok"] is False
