"""Per-task output contract gates for writing submissions."""

from __future__ import annotations

import argparse
import json
import pathlib
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ContractSpec:
    name: str
    required_fields: tuple[str, ...] = ("case_id", "result", "evidence", "status", "uncertainties")
    nested_required: dict[str, tuple[str, ...]] = field(default_factory=dict)
    target_collection: str = ""
    target_id_key: str = "id"
    require_evidence: bool = True
    success_requires_no_uncertainty: bool = True
    allowed_statuses: tuple[str, ...] = ("success", "partial", "failed")


def _get_path(data: Any, path: str) -> Any:
    current = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None
    return current


def _collection(data: dict[str, Any], spec: ContractSpec) -> list[dict[str, Any]]:
    if not spec.target_collection:
        return []
    value = _get_path(data, spec.target_collection)
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def validate_contract(data: dict[str, Any], spec: ContractSpec, *, expected_ids: set[str] | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []
    if not isinstance(data, dict):
        return {"ok": False, "spec": spec.name, "errors": ["top-level output must be an object"], "warnings": [], "checks": []}
    for path in spec.required_fields:
        value = _get_path(data, path)
        ok = value is not None
        checks.append({"check": f"required:{path}", "ok": ok})
        if not ok:
            errors.append(f"missing required field: {path}")
    for path, keys in spec.nested_required.items():
        value = _get_path(data, path)
        if not isinstance(value, dict):
            errors.append(f"nested field is not an object: {path}")
            continue
        for key in keys:
            ok = key in value and value[key] is not None
            checks.append({"check": f"required:{path}.{key}", "ok": ok})
            if not ok:
                errors.append(f"missing required nested field: {path}.{key}")
    status = data.get("status")
    if status not in spec.allowed_statuses:
        errors.append(f"invalid status: {status}")
    if status == "success" and spec.success_requires_no_uncertainty:
        uncertainties = data.get("uncertainties", data.get("uncertainty", []))
        if uncertainties:
            errors.append("success status cannot carry uncertainties")
    if spec.require_evidence:
        evidence = data.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append("evidence must be a non-empty list")
        else:
            for index, item in enumerate(evidence):
                if not isinstance(item, dict):
                    errors.append(f"evidence[{index}] must be an object")
                    continue
                if not item.get("path") or not item.get("quote"):
                    errors.append(f"evidence[{index}] requires path and quote")
    if spec.target_collection:
        rows = _collection(data, spec)
        checks.append({"check": f"collection:{spec.target_collection}", "ok": bool(rows), "count": len(rows)})
        if not rows:
            errors.append(f"target collection is empty: {spec.target_collection}")
        actual_ids = {str(row.get(spec.target_id_key, "")) for row in rows}
        if expected_ids is not None:
            missing = sorted(expected_ids - actual_ids)
            extra = sorted(actual_ids - expected_ids)
            if missing:
                errors.append(f"missing target ids: {missing}")
            if extra:
                errors.append(f"unexpected target ids: {extra}")
    return {"ok": not errors, "spec": spec.name, "errors": errors, "warnings": warnings, "checks": checks}


CONTRACT_SPECS = {
    "fidelity": ContractSpec("fidelity", nested_required={"result": []}, target_collection="result", target_id_key="id"),
    "defensive": ContractSpec("defensive", nested_required={"result": ("rewritten",)}, target_collection="result.candidates", target_id_key="phrase"),
    "scope": ContractSpec("scope", target_collection="decisions", target_id_key="candidate_id"),
    "terminology": ContractSpec("terminology", target_collection="terms", target_id_key="en"),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--spec", required=True, choices=sorted(CONTRACT_SPECS))
    parser.add_argument("--expected-ids", default="")
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    data = json.loads(pathlib.Path(args.input).read_text(encoding="utf-8"))
    expected = {item.strip() for item in args.expected_ids.split(",") if item.strip()} if args.expected_ids else None
    report = validate_contract(data, CONTRACT_SPECS[args.spec], expected_ids=expected)
    if args.output:
        pathlib.Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
