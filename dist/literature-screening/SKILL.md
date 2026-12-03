---
name: literature-screening
description: Screen and rank a finite literature candidate snapshot with explainable include/maybe/exclude labels, query-term evidence, DOI/title deduplication, year constraints, and stable tie-breaking. Use for relevance screening and intelligent ranking.
---

# Literature Screening

## Purpose

Evaluate every candidate in the provided snapshot. Return a complete, explainable screening table rather than a chat recommendation.

## Runtime contract

- Input: `/input/case.json`, `/input/task.md`, and any candidate files under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter screening \
  --options-json "$SKILL_DIR/options.json"
```

- Candidate lists are read from `candidates`, `papers`, `records`, `items`, `documents`, or `results`.
- Options may set `question`, `include_terms`, `exclude_terms`, `min_year`, `max_year`, and `top_k`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Parse the actual candidate snapshot; never invent records.
2. Tokenize the research question and each title/abstract/keyword field with CJK-aware terms.
3. Score query overlap, title overlap, inclusion/exclusion terms, and year constraints.
4. Deduplicate by normalized DOI or normalized title; mark version variants.
5. Assign `include`, `maybe`, or `exclude` with explicit reasons.
6. Sort by label, score, and original index for deterministic ties.

## Output contract

Write `/app/output/screening.json` and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.records`, `outputs.duplicates`, `outputs.top_k`;
- per-record `label`, `score`, `reasons`, `matched_terms`, `duplicate_of`, and source;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Empty candidate list: return `partial` with an explicit uncertainty.
- Missing abstract/year/DOI: score available fields and record the missing evidence.
- Conflicting criteria: preserve both reasons and mark `maybe` when appropriate.
- Duplicate records: never silently drop them; link to the retained record.

## Verification

- Confirm output record count equals input candidate count.
- Confirm every retain/maybe/exclude decision has a reason.
- Re-run and confirm identical ordering.
