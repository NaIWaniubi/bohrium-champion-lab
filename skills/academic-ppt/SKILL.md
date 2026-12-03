---
name: academic-ppt
description: Generate an editable academic PPTX from a structured outline, with consistent typography, speaker notes, slide numbering, validated slide count, and real PNG previews. Use for paper-to-PPT and template adaptation tasks.
---

# Academic PPT

## Purpose

Produce an editable presentation whose content is driven by a structured outline and whose previews are generated from the same slide data.

## Runtime contract

- Input outline: set `options.outline` to a JSON file under `/input`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter ppt \
  --options-json "$SKILL_DIR/options.json"
```

- Outline schema: `{"title": "...", "slides": [{"title": "...", "bullets": ["..."], "notes": "..."}]}`.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Parse the actual outline JSON.
2. Create a 16:9 PPTX with title, bullets, notes, and footer.
3. Render a PNG preview for each slide from the same data.
4. Reopen the PPTX and validate slide count.
5. Write a self-contained HTML preview.

## Output contract

Write `/app/output/slides.pptx`, `/app/output/preview.html`, `/app/output/previews/slide-NN.png`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.pptx_path`, `outputs.preview_path`, `outputs.slides`;
- per-slide title, bullets, notes, preview path;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Invalid outline: fail explicitly.
- Empty slides: create a single honest placeholder slide.
- Missing notes: leave notes empty.
- Never invent citations or data not present in the outline.

## Verification

- PPTX reopens successfully.
- Slide count matches outline.
- Every preview file exists and corresponds to the same title/bullets.
