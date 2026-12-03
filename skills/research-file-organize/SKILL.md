---
name: research-file-organize
description: Organize research libraries into auditable category folders with metadata sidecars, SHA-256 deduplication, version-family detection, idempotent re-runs, and rollback. Use for file classification, naming, deduplication, and batch repair.
---

# Research File Organize

## Purpose

Perform real directory operations on the provided case corpus. Preserve source evidence, detect duplicates and version families, write metadata sidecars, and leave a rollback journal.

## Runtime contract

- Input case: `/input/case.json` and `/input/task.md`; materials are under `/input`.
- Work directory: `/app/work`; final outputs: `/app/output`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter organize \
  --options-json "$SKILL_DIR/options.json"
```

- Default mode is `copy`; use `move` only when the task explicitly requires it.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Inventory actual files and permissions.
2. Extract metadata without fabricating missing fields.
3. Classify by explicit rules; put ambiguous files in `uncategorized`.
4. Normalize names and sanitize unsafe characters.
5. Deduplicate by SHA-256; never delete the only copy.
6. Detect version families using normalized title + year.
7. Copy/move files, write `.meta.json`, and append an operation journal.
8. Write `result.json` and `report.html`.

## Output contract

`/app/output/result.json` must contain:

- `case_id`, `status`;
- `outputs.applied`, `outputs.skipped`, `outputs.duplicates`, `outputs.versions`, `outputs.manifest`;
- `evidence[]` with target path and source hash;
- `uncertainty[]` for duplicates, missing metadata, and conflicts;
- `changes[]` and `metrics`.

## Failure handling

- Same target hash: skip idempotently.
- Different target content: refuse to overwrite and record the conflict.
- Corrupt/encrypted file: preserve it and record the failure.
- Interrupted run: inspect `.bohrium-organizer-journal.jsonl`; rollback only operations recorded as `ok`.

## Verification

- Re-run and confirm zero new applied operations.
- Verify every output hash equals its source hash.
- Run rollback on a copy of the corpus and confirm restoration.
