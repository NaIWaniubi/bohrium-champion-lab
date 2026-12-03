---
name: academic-review
description: Audit a research manuscript for citation/reference consistency, unsupported significance claims, missing denominators, p-value reporting, and expected methods/reporting elements. Every issue includes source evidence, location, severity, and a repair suggestion.
---

# Academic Review

## Purpose

Run deterministic, evidence-grounded checks on the actual manuscript. Report issues without inventing missing facts or issuing a publication decision.

## Runtime contract

- Input manuscript: set `options.input` to the actual PDF/DOCX/TXT path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter review \
  --options-json "$SKILL_DIR/options.json"
```

- Budget: at most 64 model requests and 900 seconds.

## Checks

1. Citation markers versus numbered reference entries.
2. p-values with nearby test identification and sample size.
3. Significance claims with p-value, effect size, or confidence interval.
4. Percentages with a nearby denominator.
5. Presence of study design, sample/recruitment, ethics, and data-availability reporting.

## Output contract

Write `/app/output/review.md`, `/app/output/review.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.review_path`, `outputs.issues`, `outputs.checks`;
- each issue: `issue_id`, `kind`, `severity`, `message`, `evidence`, `suggestion`, `line`, `status`;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Unreadable manuscript: return `failed` with the extraction error.
- Missing reporting element: mark `needs_review`, not an automatic error.
- No issues found: return success with the completed check list.
- Never fabricate citations, statistics, or methods.

## Verification

- Every issue quote must exist in the source text.
- Re-run and confirm deterministic issue ordering.
- Hand-check a fixture with one missing reference and one unsupported significance claim.
