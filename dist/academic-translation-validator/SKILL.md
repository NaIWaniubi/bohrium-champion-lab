---
name: academic-translation-validator
description: Validate an academic translation against its source for protected-span fidelity and glossary consistency. Use after translation to ensure numbers, citations, DOIs, formulas, abbreviations, and required terms are preserved.
---

# Academic Translation Validator

## Purpose

Check a translated manuscript against the actual source. This Skill validates fidelity; it does not invent a translation.

## Runtime contract

- Source document and translated Markdown must be under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter translation \
  --options-json "$SKILL_DIR/options.json"
```

- Options: `source`, `translation`, `glossary` (English → required Chinese term).
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract source text.
2. Identify protected spans: numbers, percentages, p-values, citations, DOIs, abbreviations, and formulas.
3. Read the translated text.
4. Check every protected span is preserved.
5. Check required glossary terms are used when the source term is present.
6. Write a fidelity report.

## Output contract

Write `/app/output/validated_translation.md`, `/app/output/translation_report.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.translation_path`, `outputs.report_path`, `outputs.report`;
- source/translated spans, missing spans, glossary checks;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Missing protected span: return partial and list it.
- Missing glossary term: return partial with the exact term.
- Unreadable source: fail explicitly.
- Never silently repair the translation.

## Verification

- Every source protected span appears in the translation.
- Every required glossary term is used when applicable.
- Re-run and confirm deterministic report ordering.
