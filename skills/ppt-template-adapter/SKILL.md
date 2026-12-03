---
name: ppt-template-adapter
description: Adapt a structured outline to an existing PPTX template while preserving theme, masters, layouts, fonts, and colors. Produces an editable deck, layout mapping, and PNG previews.
---

# PPT Template Adapter

## Purpose

Generate a presentation from a template without flattening or replacing its visual system.

## Runtime contract

- Provide `template.pptx` and `outline.json` under `/input`, or set `options.template` and `options.outline`.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" --case-dir /input --output-dir /app/output --adapter ppt-template --options-json "$SKILL_DIR/options.json"
```

## Method

1. Inventory slide masters, layouts, theme colors, and fonts.
2. Select layout by slide role or explicit layout name.
3. Fill title/body placeholders without overriding theme formatting.
4. Preserve template theme/master/layout parts.
5. Render PNG previews from the generated slide data.
6. Validate slide count, text, notes, and leftover placeholders.

## Output

Write `slides.pptx`, `layout_mapping.json`, `preview.html`, `previews/slide-NN.png`, and `result.json`.
