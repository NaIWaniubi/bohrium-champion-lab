---
name: research-file-search
description: Search heterogeneous research files with CJK-aware BM25, source-window evidence, hashes, and a reproducible baseline comparison. Use for literature search, evidence tracing, cross-file retrieval, and coverage analysis.
---

# Research File Search

## Purpose

Execute real retrieval over the provided case corpus. Return ranked source windows with page, SHA-256, matched terms, and an auditable `result.json`. Never return a prepared answer or invent metadata.

## Runtime contract

- Input case: `/input/case.json` and `/input/task.md`; materials are under `/input`.
- Work directory: `/app/work`; final outputs: `/app/output`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter search \
  --options-json "$SKILL_DIR/options.json"
```

- `options.json` may set `input_dir`, `queries_json`, and `exclude_names`.
- If no query file is supplied, derive queries from the actual task and write them to `/app/work/queries.json`; pass that path.
- Budget: at most 64 model requests and 900 seconds. Save partial outputs early.

## Method

1. Inventory the actual input files; do not trust labels over file contents.
2. Extract text from PDF, Office, images, and plain text with explicit failure records.
3. Build CJK/latin tokens, paragraph-aware chunks, and a BM25 index.
4. Execute every query; retain source path, page, hash, score, matched terms, and quote.
5. Compare against a filename-only baseline when gold labels exist.
6. Write `result.json` and a self-contained `report.html`.

## Output contract

`/app/output/result.json` must contain:

- `case_id`, `status` (`success|partial|failed`);
- `outputs.documents`, `outputs.hits`, `outputs.manifest`;
- `evidence[]` with `path`, `page`, `sha256`, `quote`;
- `uncertainty[]`, `changes[]`, `metrics`.

A partial result must name missing files, unsupported formats, OCR failures, and empty queries. Do not mark incomplete work as success.

## Failure handling

- Unsupported/corrupt file: record it in `uncertainty` and continue.
- No relevant hit: return an empty hit list with an explicit uncertainty note.
- Hash mismatch: stop the affected file and record `failed`.
- Never overwrite a different existing output; use a new output directory.

## Verification

- Re-run twice and compare hashes/metrics for determinism.
- Confirm every quote exists in the extracted source window.
- Confirm `result.json` validates and `report.html` opens without network access.
