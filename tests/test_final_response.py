from engine.final_response import assemble_final_response, validate_final_response


def test_fidelity_final_response_contains_full_deliverable():
    data = {"case_id": "C01", "result": [{"id": "E01", "rewritten": "The model improved accuracy by 50% [1].", "fidelity_notes": "Preserved number and citation.", "status": "success"}]}
    response = assemble_final_response(data, "fidelity")
    report = validate_final_response(response, data, "fidelity")
    assert report["ok"] is True
    assert "50%" in response and "E01" in response


def test_bare_done_is_rejected():
    data = {"case_id": "C01", "result": []}
    report = validate_final_response("done", data, "fidelity")
    assert report["ok"] is False
