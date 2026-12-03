---
name: research-data-cleaning
description: Clean CSV research tables with explicit missing-value tokens, column normalization, exact-row deduplication, IQR outlier flagging, source hashes, and a reproducible quality report. Never silently removes suspected outliers.
---

# Research Data Cleaning

## Purpose

Transform a dirty CSV into a reproducible cleaned table while preserving the original snapshot and documenting every rule.

## Runtime contract

- Input CSV: set `options.input` to the actual path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter clean \
  --options-json "$SKILL_DIR/options.json"
```

- Budget: at most 64 model requests and 900 seconds.

## Rules

1. Normalize column names to lowercase snake_case.
2. Convert blank, `-`, `NA`, `N/A`, `NaN`, `null`, `none`, and `-999` to missing.
3. Parse finite numeric values; preserve other values as text.
4. Remove only exact normalized duplicate rows.
5. Flag IQR outliers; do not delete them automatically.
6. Record source SHA-256 and all counts.

## Output contract

Write `/app/output/cleaned.csv`, `/app/output/quality_report.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.cleaned_path`, `outputs.quality_report_path`, `outputs.rows`, `outputs.report`;
- `evidence[]`, `uncertainty[]`, `changes[]`, `metrics`.

## Failure handling

- Malformed CSV: return failed with the parser error.
- Mixed-type column: preserve text and report it.
- Suspected outlier: flag with row, column, value, and bounds.
- Never impute missing values unless the task explicitly requires it.

## Verification

- Source hash remains unchanged.
- Cleaned row count plus duplicates removed equals input row count.
- Re-run and compare `cleaned.csv` byte-for-byte.
