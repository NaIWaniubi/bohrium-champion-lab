---
name: multi-document-compare
description: Build a source-grounded comparison matrix across multiple research documents, with per-document findings, shared terms, potential conflict markers, page numbers, hashes, and quotes. Use for multi-document integration and evidence comparison.
---

# Multi-document Compare

## Purpose

Compare what each document says about the same research questions without merging away source boundaries.

## Runtime contract

- Input documents: under `/input`; control files `case.json` and `task.md` are excluded.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter compare \
  --options-json "$SKILL_DIR/options.json"
```

- Questions may come from `case.json` or `options.json`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract text from every supported document.
2. Build chunks and a BM25 index.
3. For each question, select the strongest source window per document.
4. Record shared query terms and potential conflict markers.
5. Write a comparison matrix and Markdown table.

## Output contract

Write `/app/output/comparison.json`, `/app/output/comparison.md`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.comparison_path`, `outputs.matrix`;
- per-question document rows with finding, page, SHA-256, score, and matched terms;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Unreadable document: list it in uncertainty and continue.
- No hit for a document: omit it from that question's matrix and state the gap.
- Conflict marker: flag for review; do not declare a contradiction automatically.
- Never invent consensus.

## Verification

- Every matrix row has a source path and quote.
- Re-run and confirm deterministic document selection.
- Confirm shared terms are computed from actual matched terms.
