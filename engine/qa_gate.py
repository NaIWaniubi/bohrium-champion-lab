"""Deterministic QA gates aligned to the official five scoring dimensions."""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any

from .contracts import ContractError, validate_result
from .evidence import atomic_write_json
from .validate_bundle import validate_bundle


def run_qa(result_path: pathlib.Path, bundle_dir: pathlib.Path | None = None, benchmark_path: pathlib.Path | None = None) -> dict[str, Any]:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    gates: list[dict[str, Any]] = []

    def gate(name: str, dimension: str, ok: bool, evidence: str) -> None:
        gates.append({"name": name, "dimension": dimension, "ok": bool(ok), "evidence": evidence})

    try:
        validate_result(result)
        contract_ok = True
        contract_error = ""
    except ContractError as exc:
        contract_ok = False
        contract_error = str(exc)
    gate("result_contract", "actual_effect", contract_ok, contract_error or "required fields and types valid")

    evidence_rows = result.get("evidence", [])
    evidence_ok = bool(evidence_rows) and all(item.get("quote") and item.get("path") for item in evidence_rows)
    gate("evidence_presence", "actual_effect", evidence_ok, f"evidence_rows={len(evidence_rows)}")

    success_ok = result.get("status") != "success" or not result.get("uncertainty")
    gate("success_has_no_uncertainty", "reliability", success_ok, f"status={result.get('status')}, uncertainty={len(result.get('uncertainty', []))}")

    benchmark_ok = True
    benchmark_evidence = "no benchmark supplied"
    if benchmark_path and benchmark_path.is_file():
        benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
        delta = benchmark.get("delta", {})
        benchmark_ok = all(float(value) >= 0 for value in delta.values()) if delta else False
        benchmark_evidence = json.dumps(delta, ensure_ascii=False)
    gate("baseline_no_regression", "usage_gain", benchmark_ok, benchmark_evidence)

    innovation_ok = bool(result.get("outputs", {}).get("innovation_evidence"))
    gate("innovation_evidence", "innovation", innovation_ok, "outputs.innovation_evidence present" if innovation_ok else "missing outputs.innovation_evidence")

    ecosystem_ok = False
    ecosystem_evidence = "bundle_dir not supplied"
    if bundle_dir:
        bundle = validate_bundle(bundle_dir, require_github=True)
        ecosystem_ok = bundle["ok"]
        ecosystem_evidence = json.dumps({"files": bundle["files"], "errors": bundle["errors"], "warnings": bundle["warnings"]}, ensure_ascii=False)
    gate("ecosystem_bundle", "ecosystem", ecosystem_ok, ecosystem_evidence)

    return {
        "ok": all(item["ok"] for item in gates),
        "gates": gates,
        "passed": sum(item["ok"] for item in gates),
        "total": len(gates),
        "note": "These are deterministic QA gates, not the organizer's official score.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", required=True)
    parser.add_argument("--bundle-dir", default="")
    parser.add_argument("--benchmark", default="")
    args = parser.parse_args()
    report = run_qa(pathlib.Path(args.result), pathlib.Path(args.bundle_dir) if args.bundle_dir else None, pathlib.Path(args.benchmark) if args.benchmark else None)
    atomic_write_json(pathlib.Path(args.result).parent / "qa_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
