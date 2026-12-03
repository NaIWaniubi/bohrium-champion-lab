import json
import pathlib
import time

import pytest

from engine import (
    Budget,
    BudgetExceeded,
    ContractError,
    EvidenceJournal,
    atomic_write_json,
    build_result,
    file_manifest,
    sha256_file,
    validate_result,
)


def test_manifest_and_atomic_json(tmp_path: pathlib.Path):
    root = tmp_path / "input"
    root.mkdir()
    (root / "a.txt").write_text("alpha", encoding="utf-8")
    (root / "b.bin").write_bytes(b"\x00\x01\x02")
    (root / "skip").mkdir()
    (root / "skip" / "x.txt").write_text("skip", encoding="utf-8")

    rows = file_manifest(root, exclude=["skip"])
    assert [row["path"] for row in rows] == ["a.txt", "b.bin"]
    assert rows[0]["sha256"] == sha256_file(root / "a.txt")

    out = tmp_path / "out" / "result.json"
    atomic_write_json(out, {"ok": True})
    assert json.loads(out.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(out.parent.glob("*.tmp"))


def test_journal_is_append_only_and_closed(tmp_path: pathlib.Path):
    path = tmp_path / "journal.jsonl"
    with EvidenceJournal(path, case_id="case-1") as journal:
        journal.record("move", path="a.pdf", before_sha256="aaa", after_sha256="bbb")
        journal.record("skip", path="b.pdf", status="skipped", details={"reason": "encrypted"})
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    assert rows[0]["case_id"] == "case-1"
    assert rows[1]["details"]["reason"] == "encrypted"


def test_budget_limits_requests_and_time():
    budget = Budget(max_requests=2, max_seconds=1.0)
    budget.consume_request()
    budget.consume_request()
    with pytest.raises(BudgetExceeded):
        budget.consume_request()
    with pytest.raises(BudgetExceeded):
        budget.check()

    timed = Budget(max_requests=2, max_seconds=0.001, started_at=time.monotonic() - 1)
    with pytest.raises(BudgetExceeded):
        timed.check()


def test_result_contract_roundtrip_and_validation():
    result = build_result(
        "case-1",
        "partial",
        outputs={"files": []},
        evidence=[{"path": "a.pdf", "sha256": "abc"}],
        uncertainty=["one encrypted file"],
        changes=[{"op": "skip", "path": "a.pdf"}],
        metrics={"processed": 0},
    )
    validate_result(result, required_outputs=("files",))
    assert result["status"] == "partial"

    with pytest.raises(ContractError):
        validate_result({"case_id": "x"})
    with pytest.raises(ContractError):
        build_result("", "success")
    with pytest.raises(ContractError):
        build_result("x", "unknown")
