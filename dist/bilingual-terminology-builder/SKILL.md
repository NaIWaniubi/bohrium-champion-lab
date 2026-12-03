---
name: bilingual-terminology-builder
description: Extract confirmed English–Chinese term pairs from bilingual parentheticals, preserve source quotes, and separate unconfirmed term candidates into a pending-evidence table. Use for domain terminology database construction.
---

# Bilingual Terminology Builder

## Purpose

Build a terminology table from actual source text while keeping confirmed pairs separate from candidates that still need translation or review.

## Runtime contract

- Input documents: under `/input`; control files are excluded.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter terminology \
  --options-json "$SKILL_DIR/options.json"
```

- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract text from every supported document.
2. Detect `English (中文)` and `中文 (English)` patterns.
3. Record exact source quotes for confirmed pairs.
4. Collect other capitalized terms as pending candidates.
5. Write confirmed and pending CSV/JSON tables.

## Output contract

Write `/app/output/terminology.csv`, `/app/output/pending_evidence.csv`, `/app/output/terminology.json`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.terminology_path`, `outputs.pending_path`, `outputs.json_path`, `outputs.report`;
- confirmed rows with `en`, `zh`, `source`, `quote`, `status`, `evidence_type`;
- pending rows with explicit review status;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- No confirmed pairs: return partial with pending candidates.
- Unreadable document: record the warning and continue.
- Ambiguous abbreviation: keep it pending.
- Never invent a Chinese translation without source evidence.

## Verification

- Every confirmed pair has a source quote containing both terms.
- Pending rows never appear as confirmed.
- Re-run and confirm deterministic ordering.
