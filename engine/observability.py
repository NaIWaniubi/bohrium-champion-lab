"""Run observability, budgeting, and audit events for Skill execution."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import time
from typing import Any

from .budget import Budget, BudgetExceeded


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class RunContext:
    def __init__(self, case_id: str, adapter: str, *, budget: Budget | None = None, log_path: str | pathlib.Path | None = None) -> None:
        self.case_id = case_id
        self.adapter = adapter
        self.budget = budget
        self.log_path = pathlib.Path(log_path) if log_path else None
        self.started_monotonic = time.monotonic()
        self.started_at = dt.datetime.now(dt.timezone.utc).isoformat()
        self.finished_at: str | None = None
        self.status = "running"
        self.requests_used = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost_usd = 0.0
        self.errors: list[dict[str, Any]] = []
        self.input_hashes: dict[str, str] = {}
        self.output_hashes: dict[str, str] = {}
        self._events: list[dict[str, Any]] = []
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def event(self, name: str, **data: Any) -> dict[str, Any]:
        row = {"timestamp": dt.datetime.now(dt.timezone.utc).isoformat(), "event": name, "case_id": self.case_id, "adapter": self.adapter, **data}
        self._events.append(row)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        return row

    def record_request(self, *, input_tokens: int = 0, output_tokens: int = 0, cost_usd: float = 0.0) -> None:
        try:
            if self.budget:
                self.budget.consume_request()
        except BudgetExceeded as exc:
            self.record_error("BudgetExceeded", str(exc))
            self.set_status("failed")
            raise
        self.requests_used += 1
        self.input_tokens += int(input_tokens)
        self.output_tokens += int(output_tokens)
        self.cost_usd += float(cost_usd)
        self.event("model_request", input_tokens=input_tokens, output_tokens=output_tokens, cost_usd=cost_usd)

    def record_error(self, error_type: str, message: str) -> None:
        row = {"type": error_type, "message": message, "timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}
        self.errors.append(row)
        self.event("error", **row)

    def hash_inputs(self, paths: list[str | pathlib.Path]) -> dict[str, str]:
        for item in paths:
            path = pathlib.Path(item)
            if path.is_file():
                self.input_hashes[str(path)] = _sha256(path)
        self.event("input_hashes", hashes=dict(self.input_hashes))
        return dict(self.input_hashes)

    def hash_outputs(self, paths: list[str | pathlib.Path]) -> dict[str, str]:
        for item in paths:
            path = pathlib.Path(item)
            if path.is_file():
                self.output_hashes[str(path)] = _sha256(path)
        self.event("output_hashes", hashes=dict(self.output_hashes))
        return dict(self.output_hashes)

    def set_status(self, status: str) -> None:
        self.status = status
        self.event("status", status=status)

    def snapshot(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "adapter": self.adapter,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_sec": round(time.monotonic() - self.started_monotonic, 6),
            "requests_used": self.requests_used,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 8),
            "errors": self.errors,
            "input_hashes": self.input_hashes,
            "output_hashes": self.output_hashes,
            "budget": self.budget.snapshot() if self.budget else None,
            "event_count": len(self._events),
        }

    def close(self, status: str | None = None) -> dict[str, Any]:
        if status:
            self.status = status
        self.finished_at = dt.datetime.now(dt.timezone.utc).isoformat()
        self.event("run_finished", status=self.status)
        return self.snapshot()

    def __enter__(self) -> "RunContext":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type:
            self.record_error(exc_type.__name__, str(exc))
            self.close("failed")
        else:
            self.close()
