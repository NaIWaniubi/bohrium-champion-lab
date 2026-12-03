"""Academic PPTX generation with validated editable slides and PNG previews."""

from __future__ import annotations

import argparse
import json
import pathlib
import textwrap
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .report import render_report


def _load_outline(path: pathlib.Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list):
        raise ValueError("outline must be an object with a slides list")
    return data


def _png_preview(title: str, bullets: list[str], path: pathlib.Path, index: int) -> None:
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1280, 720), "white")
    draw = ImageDraw.Draw(image)
    try:
        font_title = ImageFont.truetype("arial.ttf", 42)
        font_body = ImageFont.truetype("arial.ttf", 26)
        font_small = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        font_title = font_body = font_small = ImageFont.load_default()
    draw.rectangle((0, 0, 1280, 16), fill="#2563eb")
    draw.text((70, 55), title, fill="#102a43", font=font_title)
    y = 150
    for bullet in bullets:
        lines = textwrap.wrap(str(bullet), width=58) or [""]
        for line in lines:
            draw.text((90, y), f"• {line}" if line == lines[0] else f"  {line}", fill="#172033", font=font_body)
            y += 38
        y += 12
    draw.text((70, 670), f"Slide {index}", fill="#64748b", font=font_small)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def generate_ppt(outline_path: pathlib.Path, output_dir: pathlib.Path) -> dict[str, Any]:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    output_dir.mkdir(parents=True, exist_ok=True)
    outline = _load_outline(outline_path)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    title = str(outline.get("title", "Research Presentation"))
    slides = outline["slides"]
    if not slides:
        slides = [{"title": title, "bullets": ["No content provided"], "notes": ""}]
    previews: list[dict[str, Any]] = []
    for index, slide in enumerate(slides, start=1):
        layout = prs.slide_layouts[6]
        ppt_slide = prs.slides.add_slide(layout)
        slide_title = str(slide.get("title", f"Slide {index}"))
        bullets = [str(item) for item in slide.get("bullets", [])]
        title_box = ppt_slide.shapes.add_textbox(Inches(0.7), Inches(0.45), Inches(12), Inches(0.8))
        title_frame = title_box.text_frame
        title_frame.text = slide_title
        for paragraph in title_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(32)
                run.font.bold = True
        body_box = ppt_slide.shapes.add_textbox(Inches(0.9), Inches(1.55), Inches(11.6), Inches(4.9))
        body_frame = body_box.text_frame
        body_frame.word_wrap = True
        for bullet_index, bullet in enumerate(bullets):
            paragraph = body_frame.paragraphs[0] if bullet_index == 0 else body_frame.add_paragraph()
            paragraph.text = bullet
            paragraph.level = 0
            paragraph.font.size = Pt(24)
        notes = str(slide.get("notes", ""))
        if notes:
            ppt_slide.notes_slide.notes_text_frame.text = notes
        footer = ppt_slide.shapes.add_textbox(Inches(0.7), Inches(6.9), Inches(12), Inches(0.3))
        footer.text_frame.text = f"{title} — {index}/{len(slides)}"
        for paragraph in footer.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(10)
        preview_path = output_dir / "previews" / f"slide-{index:02d}.png"
        _png_preview(slide_title, bullets, preview_path, index)
        previews.append({"slide": index, "title": slide_title, "bullets": bullets, "notes": notes, "preview": preview_path.relative_to(output_dir).as_posix()})
    pptx_path = output_dir / "slides.pptx"
    prs.save(pptx_path)

    check = Presentation(pptx_path)
    slide_count_ok = len(check.slides) == len(slides)
    html = ["<!doctype html><html><head><meta charset='utf-8'><title>PPT Preview</title><style>body{font:16px system-ui;max-width:1100px;margin:30px auto}img{max-width:100%;border:1px solid #ddd}section{margin:30px 0}</style></head><body>"]
    html.append(f"<h1>{title}</h1>")
    for item in previews:
        html.append(f"<section><h2>{item['title']}</h2><img src='{item['preview']}'><ul>{''.join('<li>'+b+'</li>' for b in item['bullets'])}</ul></section>")
    html.append("</body></html>")
    (output_dir / "preview.html").write_text("".join(html), encoding="utf-8")
    result = build_result(
        case_id=outline_path.stem,
        status="success" if slide_count_ok else "partial",
        outputs={"pptx_path": "slides.pptx", "preview_path": "preview.html", "slides": previews},
        evidence=[{"path": "outline.json", "quote": json.dumps(slide, ensure_ascii=False)} for slide in slides],
        uncertainty=[] if slide_count_ok else ["PPTX slide count validation failed"],
        metrics={"slides": len(slides), "previews": len(previews), "slide_count_ok": slide_count_ok},
    )
    validate_result(result, required_outputs=("pptx_path", "preview_path", "slides"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outline", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = generate_ppt(pathlib.Path(args.outline), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
