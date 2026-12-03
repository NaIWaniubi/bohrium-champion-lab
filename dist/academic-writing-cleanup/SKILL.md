---
name: academic-writing-cleanup
description: Conservatively remove filler and flag defensive academic phrasing while preserving numbers, p-values, citations, DOIs, abbreviations, and formulas. Produces a rewritten manuscript plus a protected-span fidelity report.
---

# Academic Writing Cleanup

## Purpose

Improve clarity without changing scientific meaning. Every protected span must remain byte-identical.

## Runtime contract

- Input manuscript: set `options.input` to the actual TXT/MD/DOCX/PDF path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter writing \
  --options-json "$SKILL_DIR/options.json"
```

- `mode`: `defensive` or `fidelity`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract the actual manuscript text.
2. Identify protected spans: citations, numbers, percentages, p-values, DOIs, abbreviations, and formulas.
3. Remove only explicit filler phrases and normalize whitespace.
4. In `defensive` mode, flag hedging/intensifier phrases for review rather than silently deleting scientific nuance.
5. Compare protected-span sequences before and after.

## Output contract

Write `/app/output/rewritten.md`, `/app/output/writing_report.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.rewritten_path`, `outputs.rewritten`, `outputs.changes`, `outputs.fidelity`;
- `fidelity_ok`, protected spans before/after, defensive phrases, and change log;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Protected span changed: return `partial` and require manual review.
- Unreadable input: return `failed`.
- Ambiguous defensive phrase: flag it; do not rewrite automatically.
- Never add facts, citations, or numerical claims.

## Verification

- Confirm all protected spans are unchanged and in the same order.
- Confirm no filler phrase remains unless it is inside a protected span.
- Re-run and confirm deterministic output.
