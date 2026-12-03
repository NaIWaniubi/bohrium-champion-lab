---
name: research-data-visualization
description: Generate publication-oriented scatter, line, and bar charts directly from CSV rows, with explicit column mapping, source hashes, chart data, SVG, and PNG exports. Every mark is traceable to an input row.
---

# Research Data Visualization

## Purpose

Create a chart whose visual elements map one-to-one to source data and whose exports are inspectable without external assets.

## Runtime contract

- Input CSV: set `options.input` to the actual path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter chart \
  --options-json "$SKILL_DIR/options.json"
```

- Options: `x_column`, `y_column`, `kind` (`scatter|line|bar`), `title`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Read the actual CSV headers and rows.
2. Map x/y columns explicitly.
3. Skip nonnumeric rows with a recorded reason.
4. Compute scales and render SVG with axes, labels, title, and source note.
5. Render PNG from the same SVG.
6. Write `chart_data.json` with every mapped point.

## Output contract

Write `/app/output/chart.svg`, `/app/output/chart.png`, `/app/output/chart_data.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.svg_path`, `outputs.png_path`, `outputs.data_path`, `outputs.chart`;
- source SHA-256, mapped points, skipped rows;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Nonnumeric row: skip and record it.
- No numeric points: fail explicitly.
- PNG renderer unavailable: return partial with SVG intact.
- Never smooth, impute, or alter values silently.

## Verification

- Point count plus skipped rows equals input row count.
- Every point in `chart_data.json` comes from a source row.
- Open SVG and PNG and confirm axes/labels are legible.
