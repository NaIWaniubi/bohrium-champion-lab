"""Structured result contract shared by every challenge adapter."""

from __future__ import annotations

from typing import Any


class ContractError(ValueError):
    pass


def build_result(
    case_id: str,
    status: str,
    *,
    outputs: dict[str, Any] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    uncertainty: list[str] | None = None,
    changes: list[dict[str, Any]] | None = None,
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(case_id, str) or not case_id.strip():
        raise ContractError("case_id must be a non-empty string")
    if status not in {"success", "partial", "failed"}:
        raise ContractError("status must be success, partial, or failed")
    return {
        "case_id": case_id,
        "status": status,
        "outputs": outputs or {},
        "evidence": evidence or [],
        "uncertainty": uncertainty or [],
        "changes": changes or [],
        "metrics": metrics or {},
    }


def validate_result(result: dict[str, Any], required_outputs: tuple[str, ...] = ()) -> dict[str, Any]:
    if not isinstance(result, dict):
        raise ContractError("result must be an object")
    for key in ("case_id", "status", "outputs", "evidence", "uncertainty", "changes", "metrics"):
        if key not in result:
            raise ContractError(f"missing required field: {key}")
    if not isinstance(result["case_id"], str) or not result["case_id"].strip():
        raise ContractError("case_id must be a non-empty string")
    if result["status"] not in {"success", "partial", "failed"}:
        raise ContractError("invalid status")
    if not isinstance(result["outputs"], dict):
        raise ContractError("outputs must be an object")
    for key in required_outputs:
        if key not in result["outputs"]:
            raise ContractError(f"missing required output: {key}")
    for key in ("evidence", "uncertainty", "changes"):
        if not isinstance(result[key], list):
            raise ContractError(f"{key} must be a list")
    if not isinstance(result["metrics"], dict):
        raise ContractError("metrics must be an object")
    if result["status"] == "success" and result["uncertainty"]:
        raise ContractError("success result cannot carry uncertainty entries")
    return result
