---
name: editing-scope-classifier
description: Classify academic writing candidates as edit or keep using context-level protections for definitions, method steps, conditions, negation scope, and evidence boundaries. Designed to avoid severe false-positive edits.
---

# Editing Scope Classifier

## Purpose

Separate “contains a surface pattern” from “should be edited.” Protect normal academic expressions that carry essential meaning.

## Runtime contract

- Input case: `/input/case.json` with `candidates[]` containing `id`, `text`, and optional `context`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter scope \
  --options-json "$SKILL_DIR/options.json"
```

- Budget: at most 64 model requests and 900 seconds.

## Method

1. Read every candidate and its surrounding context.
2. Detect calibrated editing patterns.
3. Check for protected academic functions before proposing an edit.
4. Return `edit` or `keep` with reason, confidence, matched patterns, and protected functions.
5. Preserve candidate IDs and full coverage.

## Output contract

Write `/app/output/scope_decisions.json` and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.decisions_path`, `outputs.decisions`;
- candidate ID, label, reason, confidence, edit patterns, protected functions, and evidence;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Empty candidate list: return partial.
- Protected function found: default to `keep`.
- No calibrated pattern found: default to `keep`.
- Never delete or weaken a candidate solely because it matches a surface pattern.

## Verification

- Output decision count equals input candidate count.
- Every decision has a reason and evidence.
- Re-run and confirm deterministic labels.
