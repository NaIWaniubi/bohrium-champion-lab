---
name: experiment-design
description: Generate a structured experiment plan from a research question, variables, controls, and constraints, with explicit assumptions, confounders, risks, stop criteria, and reproducibility requirements. Use for experiment design, feasibility review, and parameter planning.
---

# Experiment Design

## Purpose

Turn a stated research question into a checkable experimental plan without inventing domain facts or hiding assumptions.

## Runtime contract

- Input case: `/input/case.json` and `/input/task.md`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter experiment \
  --options-json "$SKILL_DIR/options.json"
```

- Options may set `question`, `objective`, `independent_variables`, `dependent_variables`, `controls`, `constraints`, and `minimum_effect`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Read the actual question and provided variables.
2. State a testable hypothesis.
3. Define independent, dependent, and control variables.
4. List assumptions, confounders, risks, and stop criteria.
5. Produce ordered procedural steps and reproducibility evidence.

## Output contract

Write `/app/output/experiment_plan.md`, `/app/output/experiment_plan.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.plan_path`, `outputs.plan`;
- hypothesis, variables, controls, constraints, assumptions, steps, risks, stop criteria, reproducibility;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Missing question: return partial and state the gap.
- Missing variables: use explicit placeholders and mark them as assumptions.
- Never invent sample size, effect size, or domain constants.
- Feasibility claims must be tied to stated constraints.

## Verification

- Every variable in the hypothesis appears in the variable lists.
- Every step is actionable and ordered.
- Re-run and confirm deterministic plan output.
