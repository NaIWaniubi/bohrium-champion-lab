---
name: graphics-qa
description: Inspect scientific PNG/JPG/SVG/PDF figures for readability, dimensions, transparency, external resources, series consistency, and export completeness. Produces a machine-readable QA report.
---

# Graphics QA

## Purpose

Validate scientific figure files before submission without altering their content.

## Runtime contract

- Provide figure paths in `options.json` as `paths`, optionally `same_size: true`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" --case-dir /input --output-dir /app/output --adapter graphics --options-json "$SKILL_DIR/options.json"
```

## Checks

- PNG/JPG: format, dimensions, mode, alpha, DPI, byte size.
- PDF: page count, page dimensions, text and image presence.
- SVG: dimensions/viewBox, external resources, colors, fonts, text elements.
- Series: identical dimensions and consistent style signatures.
- Export: missing, empty, unreadable, or unsupported files.

## Output

Write `/app/output/graphics_report.json` and `/app/output/result.json` with per-file metadata, errors, warnings, and metrics.
