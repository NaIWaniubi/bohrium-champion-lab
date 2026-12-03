---
name: research-data-analysis
description: Profile CSV and XLSX research tables with reproducible statistics, missing-value counts, numeric summaries, Markdown reports, and self-contained SVG charts. Use for multi-step exploratory data analysis.
---

# Research Data Analysis

## Purpose

Execute real tabular analysis on the provided case data. Produce deterministic profiles, summary statistics, warnings, and inspectable reports without hiding failures.

## Runtime contract

- Input case: `/input/case.json` and `/input/task.md`; data files are under `/input`.
- Work directory: `/app/work`; final outputs: `/app/output`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter analyze \
  --options-json "$SKILL_DIR/options.json"
```

- Budget: at most 64 model requests and 900 seconds.

## Method

1. Discover actual CSV/XLSX files.
2. Detect headers, row counts, missing values, and unique counts.
3. Infer numeric columns only when at least 80% of present values parse as finite numbers.
4. Compute min, max, mean, median, and sample standard deviation.
5. Write `analysis.json`, `report.md`, `means.svg`, `result.json`, and `report.html`.

## Output contract

`/app/output/result.json` must contain:

- `case_id`, `status`;
- `outputs.analysis_path`, `outputs.report_path`, `outputs.chart_path`, `outputs.tables`;
- `evidence[]` with table path and row/column counts;
- `uncertainty[]` and `metrics`.

## Failure handling

- Malformed table: preserve the error and continue with other files.
- Mixed-type column: classify as text and include examples.
- Empty sheet: skip with a warning.
- Never impute missing values unless the task explicitly requires it.

## Verification

- Re-run and compare `analysis.json` byte-for-byte.
- Confirm summary statistics on a hand-checkable fixture.
- Confirm the SVG opens without external assets.
