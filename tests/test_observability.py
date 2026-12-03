import json
import pathlib

import pytest

from engine.budget import Budget, BudgetExceeded
from engine.observability import RunContext


def test_run_context_records_requests_hashes_and_events(tmp_path: pathlib.Path):
    source = tmp_path / "in.txt"
    source.write_text("input", encoding="utf-8")
    output = tmp_path / "out.txt"
    output.write_text("output", encoding="utf-8")
    log = tmp_path / "run.jsonl"
    with RunContext("C01", "search", log_path=log) as ctx:
        ctx.hash_inputs([source])
        ctx.record_request(input_tokens=10, output_tokens=5, cost_usd=0.01)
        ctx.hash_outputs([output])
        ctx.set_status("success")
    snapshot = ctx.snapshot()
    assert snapshot["requests_used"] == 1
    assert snapshot["input_tokens"] == 10
    assert snapshot["status"] == "success"
    assert snapshot["input_hashes"] and snapshot["output_hashes"]
    assert log.is_file()
    assert len(log.read_text(encoding="utf-8").splitlines()) >= 4


def test_run_context_budget_exceeded_is_recorded(tmp_path: pathlib.Path):
    budget = Budget(max_requests=1, max_seconds=10)
    with RunContext("C01", "search", budget=budget) as ctx:
        ctx.record_request()
        with pytest.raises(BudgetExceeded):
            ctx.record_request()
    assert ctx.snapshot()["status"] == "failed"
    assert ctx.snapshot()["errors"][0]["type"] == "BudgetExceeded"
