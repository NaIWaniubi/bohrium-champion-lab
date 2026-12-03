---
name: defensive-expression-rewrite
description: Detect and conservatively remove defensive academic wording while protecting definitions, method steps, conditions, negation scope, and evidence boundaries. Produces rewritten text, candidate-level reasons, and protected-span fidelity evidence.
---

# Defensive Expression Rewrite

## Purpose

Clean defensive or AI-style wording from scientific text without weakening necessary qualifications or protected academic functions.

## Runtime contract

- Input manuscript: set `options.input` to the actual TXT/MD/DOCX/PDF path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter defensive \
  --options-json "$SKILL_DIR/options.json"
```

- `mode`: `prevention` or `removal`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract the actual manuscript text.
2. Locate calibrated defensive phrases and their sentence context.
3. Protect definitions, method steps, conditions, negation scope, and evidence boundaries.
4. In `removal` mode, delete only unprotected defensive wording.
5. Verify protected spans are unchanged.
6. Write rewritten text and a candidate-level report.

## Output contract

Write `/app/output/rewritten.md`, `/app/output/defensive_report.json`, and `/app/output/result.json` containing:

- official fields `case_id`, `result`, `evidence`, `status`, `uncertainties`;
- compatibility fields `outputs`, `changes`, `metrics`;
- candidate phrase, sentence, line, protected function, action, replacement, and reason;
- protected-span before/after comparison.

## Failure handling

- Protected context: keep the phrase and explain why.
- Ambiguous phrase: mark `review` in prevention mode.
- Protected span changed: return partial.
- Never remove a qualification that carries scientific meaning.

## Verification

- Every removal has a sentence-level reason.
- Every protected span is unchanged.
- Re-run and confirm deterministic candidate ordering.
