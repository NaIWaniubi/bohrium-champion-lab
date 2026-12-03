---
name: research-document-analysis
description: Inventory formulas and embedded figures in research documents, validate formula delimiter/brace balance, and record page-level source evidence. Use for document parsing, formula inspection, and figure extraction preparation.
---

# Research Document Analysis

## Purpose

Create a reproducible inventory of formulas and figures without claiming semantic understanding that was not performed.

## Runtime contract

- Input document: set `options.input` to the actual PDF path under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter doc-analysis \
  --options-json "$SKILL_DIR/options.json"
```

- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract actual PDF text.
2. Find inline/display formulas and check delimiter/brace balance.
3. Enumerate embedded PDF images with page, xref, dimensions, extension, and byte size.
4. Write a machine-readable inventory and evidence report.

## Output contract

Write `/app/output/document_analysis.json` and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.analysis_path`, `outputs.formulas`, `outputs.figures`;
- formula text, line, balance status;
- figure page, index, xref, dimensions, extension, bytes;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Unreadable PDF: return failed.
- Unbalanced formula: keep it in the inventory and flag it.
- No embedded images: return an empty figure list, not an error.
- Do not infer figure meaning from metadata alone.

## Verification

- Every formula quote exists in extracted text.
- Re-run and confirm identical inventory ordering.
- Confirm figure metadata matches the PDF objects.
