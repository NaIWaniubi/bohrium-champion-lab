"""Structured experiment design assistant with explicit assumptions and checks."""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .report import render_report


def generate_plan(case_dir: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    case_path = case_dir / "case.json"
    data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.is_file() else {}
    question = str(options.get("question") or data.get("question") or data.get("research_question") or "")
    objective = str(options.get("objective") or data.get("objective") or "Test the stated research question with a reproducible, controlled experiment.")
    constraints = list(options.get("constraints") or data.get("constraints") or [])
    independent = list(options.get("independent_variables") or data.get("independent_variables") or ["treatment"])
    dependent = list(options.get("dependent_variables") or data.get("dependent_variables") or ["primary outcome"])
    controls = list(options.get("controls") or data.get("controls") or ["untreated control", "sham procedure where applicable"])
    min_effect = options.get("minimum_effect", data.get("minimum_effect"))
    plan = {
        "question": question,
        "objective": objective,
        "hypothesis": f"Changing {', '.join(map(str, independent))} will produce a measurable difference in {', '.join(map(str, dependent))}.",
        "independent_variables": independent,
        "dependent_variables": dependent,
        "controls": controls,
        "constraints": constraints,
        "minimum_effect": min_effect,
        "assumptions": ["The stated variables are measurable with available instruments.", "The control condition is ethically and operationally feasible.", "The sample plan must be confirmed against expected variance and attrition."],
        "steps": [
            "Define inclusion/exclusion criteria and record them before data collection.",
            "Pilot the procedure and estimate measurement noise.",
            "Randomize allocation where applicable and blind outcome assessment where feasible.",
            "Collect raw data with timestamps, instrument IDs, and operator notes.",
            "Run predefined quality checks before unblinding or subgroup analysis.",
            "Analyze the primary outcome first, then secondary outcomes and sensitivity analyses.",
        ],
        "confounders": ["baseline differences", "instrument drift", "operator effects", "batch effects", "missing data"],
        "risks": ["underpowered sample", "contamination between conditions", "unblinded assessment", "protocol deviations"],
        "stop_criteria": ["predefined safety threshold", "data quality failure", "protocol deviation that invalidates the comparison"],
        "reproducibility": ["versioned protocol", "raw data snapshot", "analysis script", "environment manifest", "deviation log"],
    }
    lines = ["# Experiment Plan", "", f"## Question\n{question or 'Not provided'}", "", f"## Objective\n{objective}", "", "## Hypothesis", plan["hypothesis"], "", "## Variables"]
    lines += [f"- Independent: {item}" for item in independent] + [f"- Dependent: {item}" for item in dependent] + [f"- Control: {item}" for item in controls]
    lines += ["", "## Steps"] + [f"{i}. {step}" for i, step in enumerate(plan["steps"], 1)]
    lines += ["", "## Assumptions"] + [f"- {item}" for item in plan["assumptions"]]
    lines += ["", "## Risks"] + [f"- {item}" for item in plan["risks"]]
    lines += ["", "## Reproducibility"] + [f"- {item}" for item in plan["reproducibility"]]
    (output_dir / "experiment_plan.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    atomic_write_json(output_dir / "experiment_plan.json", plan)
    result = build_result(
        case_id=str(data.get("case_id", case_dir.name)),
        status="success" if question else "partial",
        outputs={"plan_path": "experiment_plan.md", "plan": plan},
        evidence=[{"path": "case.json", "quote": question or objective}],
        uncertainty=[] if question else ["research question not provided"],
        metrics={"steps": len(plan["steps"]), "variables": len(independent) + len(dependent), "controls": len(controls), "assumptions": len(plan["assumptions"])},
    )
    validate_result(result, required_outputs=("plan_path", "plan"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--options-json", default="")
    args = parser.parse_args()
    options = json.loads(pathlib.Path(args.options_json).read_text(encoding="utf-8")) if args.options_json else {}
    result = generate_plan(pathlib.Path(args.case_dir), pathlib.Path(args.output_dir), options)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
