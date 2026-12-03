---
name: literature-review
description: Generate an evidence-grounded literature review from a local research corpus with extractive citations, source windows, page numbers, hashes, and explicit limitations. Use for literature synthesis and research review tasks.
---

# Literature Review

## Purpose

Write a structured review whose every factual sentence is linked to a source window in the provided corpus. Prefer honest extractive synthesis over unsupported generation.

## Runtime contract

- Input case: `/input/case.json` and `/input/task.md`; materials are under `/input`.
- Work directory: `/app/work`; final outputs: `/app/output`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter litreview \
  --options-json "$SKILL_DIR/options.json"
```

- Questions may come from `case.json` or `options.json`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract actual text and metadata from all supported files.
2. Build chunks and a BM25 index.
3. For each question, retrieve the strongest source windows.
4. Select extractive sentences with direct term overlap.
5. Attach citation IDs, path, page, SHA-256, and quote.
6. Write scope, per-question synthesis, limitations, and references.

## Output contract

`/app/output/result.json` must contain:

- `case_id`, `status`;
- `outputs.review_path`, `outputs.review`, `outputs.references`;
- `evidence[]` with `citation_id`, `path`, `page`, `sha256`, `quote`;
- `uncertainty[]` and `metrics`.

Also write `/app/output/review.md` and `/app/output/report.html`.

## Failure handling

- No supporting passage: state that no evidence was found.
- Unsupported file: list it under limitations.
- Conflicting sources: present both citations and describe the conflict.
- Never invent DOI, authors, year, journal, or experimental results.

## Verification

- Every citation ID in the review must exist in `references`.
- Every quote must be present in the source window.
- Re-run and confirm deterministic citation ordering.
