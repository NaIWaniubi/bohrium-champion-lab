---
name: fidelity-rewrite
description: Rewrite only numbered/highlighted scientific passages for clarity while preserving facts, conditions, citations, evidence relations, claim strength, and locked spans. Produces drop-in replacements plus a fidelity checklist and deterministic validation.
---

# Fidelity Rewrite

## Purpose

Rewrite the assigned E01–E08 passages in a scientific Word manuscript. Improve clarity, reduce mechanical repetition, and remove AI-style filler without changing scientific meaning.

## Non-negotiable constraints

- Edit only numbered or yellow-highlighted target passages; unnumbered paragraphs are read-only context.
- Preserve numbers, units, p-values, citations, DOIs, abbreviations, formulas, conditions, negation scope, research status, and claim strength.
- Never turn a plan, constructed example, or explanation into a completed result.
- Never add facts, citations, or stronger causal language.
- C01 E01 may remain unchanged when the original is already clear; explain why in the checklist.

## Runtime contract

- Input Word: set `options.input_docx` to the actual manuscript path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Work in `/app/work`; final outputs in `/app/output`.
- Budget: at most 64 model requests and 900 seconds.

## Workflow

1. Read the full manuscript for context, but mark only E01–E08/highlighted passages as editable.
2. For each target, write a drop-in replacement and a fidelity note to `/app/work/rewrites.json`:

```json
{
  "case_id": "C01",
  "rewrites": [
    {
      "id": "E01",
      "rewritten": "drop-in replacement text",
      "fidelity_notes": "what changed; what factual/evidence boundaries were preserved; any item needing review"
    }
  ]
}
```

3. Run the deterministic validator:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter fidelity \
  --options-json "$SKILL_DIR/options.json"
```

4. Read `/app/output/result.json` and `/app/output/fidelity_checklist.md`.
5. If any protected span is missing or changed, revise the affected rewrite and rerun.
6. The final response must contain the complete rewritten passages and the fidelity checklist, not only file paths.

## Output contract

`/app/output/result.json` must use the task's unified fields:

- `case_id`;
- `result`: list of `{id, original, rewritten, fidelity_notes, status, protected_spans_before, protected_spans_after, fidelity_ok}`;
- `evidence`: original/rewritten pairs and protected-span comparisons;
- `status`: `success|partial|failed` with reason;
- `uncertainties`: missing targets, unexpected IDs, protected-span mismatches, and unresolved review items;
- `metrics`: target/rewrite counts and fidelity failures.

Also write `/app/output/fidelity_checklist.md` and `/app/output/report.html`.

## Self-check before completion

- Every target ID appears exactly once.
- Every replacement is directly usable in the manuscript.
- Every protected span is unchanged and in the same order.
- Every fidelity note states what was preserved, not only that the text was improved.
- No unnumbered paragraph was edited.
- Any unresolved issue is marked `partial` with an explicit uncertainty.
