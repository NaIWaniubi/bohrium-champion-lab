"""Adapt structured outlines to an existing PPTX template.

The template is opened as the base presentation. Existing slides are removed,
then new slides are added from its own layouts so masters, layouts, theme
fonts, and theme colors remain inherited rather than recreated.
"""

from __future__ import annotations

import argparse
import html
import io
import json
import math
import pathlib
import re
import unicodedata
import zipfile
from hashlib import sha256
from typing import Any, Iterable

from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .report import render_report


A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS = {"a": A_NS, "p": P_NS}
THEME_COLOR_KEYS = (
    "dk1",
    "lt1",
    "dk2",
    "lt2",
    "accent1",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hlink",
    "folHlink",
)
ROLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "title": ("cover", "title slide", "title only", "封面", "标题页", "首页"),
    "section": ("section", "divider", "章节", "目录", "分节"),
    "comparison": ("comparison", "two content", "two-column", "对比", "双栏", "两栏"),
    "content": ("title and content", "content", "正文", "内容", "项目"),
    "closing": ("closing", "thank", "thanks", "结束", "谢谢", "致谢", "结束页"),
}
CLOSING_WORDS = ("thank", "thanks", "q&a", "questions", "谢谢", "感谢", "致谢", "结束")
SECTION_WORDS = ("chapter", "section", "agenda", "outline", "目录", "章节", "分节")
COMPARISON_WORDS = ("comparison", "compare", "versus", "vs", "pros and cons", "对比", "比较", "双栏", "优劣")
PLACEHOLDER_PROMPTS = ("click to add", "click to edit", "单击此处", "单击以添加", "lorem ipsum", "[insert", "todo:", "xxx")
THEME_ENUM_TO_KEY = {
    "ACCENT_1": "accent1",
    "ACCENT_2": "accent2",
    "ACCENT_3": "accent3",
    "ACCENT_4": "accent4",
    "ACCENT_5": "accent5",
    "ACCENT_6": "accent6",
    "BACKGROUND_1": "lt1",
    "BACKGROUND_2": "lt2",
    "TEXT_1": "dk1",
    "TEXT_2": "dk2",
    "HYPERLINK": "hlink",
    "FOLLOWED_HYPERLINK": "folHlink",
}


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return re.sub(r"[\s_\-]+", " ", text).strip()


def _contains_any(text: str, words: Iterable[str]) -> bool:
    return any(_norm(word) in text for word in words)


def _enum_name(value: Any) -> str:
    return str(getattr(value, "name", value)).upper()


def _load_outline(path: pathlib.Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list):
        raise ValueError("outline must be an object with a slides list")
    for index, slide in enumerate(data["slides"], start=1):
        if not isinstance(slide, dict):
            raise ValueError(f"outline slide {index} must be an object")
    return data


def _coerce_slides(outline: dict[str, Any]) -> list[dict[str, Any]]:
    raw_slides = outline.get("slides", [])
    if not raw_slides:
        raw_slides = [{"title": str(outline.get("title", "Presentation")), "bullets": ["No content provided"]}]
    slides: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_slides, start=1):
        bullets_value = raw.get("bullets", [])
        if bullets_value is None:
            bullets: list[str] = []
        elif isinstance(bullets_value, str):
            bullets = [bullets_value]
        elif isinstance(bullets_value, list):
            bullets = [str(item) for item in bullets_value]
        else:
            raise ValueError(f"outline slide {index} bullets must be a list or string")
        if not bullets:
            for key in ("content", "text", "body"):
                value = raw.get(key)
                if isinstance(value, str) and value.strip():
                    bullets = [value]
                    break
        slides.append(
            {
                "index": index,
                "title": str(raw.get("title", f"Slide {index}")),
                "bullets": bullets,
                "notes": str(raw.get("notes", "")),
                "raw": raw,
            }
        )
    return slides


def _theme_from_master(master: Any) -> dict[str, Any] | None:
    for rel in master.part.rels.values():
        if rel.reltype == RT.THEME:
            part = rel.target_part
            root = etree.fromstring(part.blob)
            colors: dict[str, str] = {}
            for key in THEME_COLOR_KEYS:
                node = root.find(f".//a:clrScheme/a:{key}", NS)
                if node is None:
                    continue
                srgb = node.find("a:srgbClr", NS)
                sys_color = node.find("a:sysClr", NS)
                if srgb is not None:
                    colors[key] = str(srgb.get("val", "")).upper()
                elif sys_color is not None:
                    colors[key] = str(sys_color.get("lastClr", sys_color.get("val", ""))).upper()
            fonts: dict[str, dict[str, str]] = {}
            for key, label in (("majorFont", "major_font"), ("minorFont", "minor_font")):
                node = root.find(f".//a:fontScheme/a:{key}", NS)
                if node is None:
                    continue
                fonts[label] = {
                    "latin": str(node.find("a:latin", NS).get("typeface", "")) if node.find("a:latin", NS) is not None else "",
                    "east_asian": str(node.find("a:ea", NS).get("typeface", "")) if node.find("a:ea", NS) is not None else "",
                    "complex_script": str(node.find("a:cs", NS).get("typeface", "")) if node.find("a:cs", NS) is not None else "",
                }
            return {"part": str(part.partname), "colors": colors, **fonts}
    return None


def _inventory_template(prs: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    masters: list[dict[str, Any]] = []
    layouts: list[dict[str, Any]] = []
    themes: list[dict[str, Any]] = []
    for master_index, master in enumerate(prs.slide_masters):
        theme = _theme_from_master(master)
        if theme:
            themes.append(theme)
        masters.append(
            {
                "index": master_index,
                "name": master.name or f"Master {master_index + 1}",
                "part": str(master.part.partname),
                "layout_count": len(master.slide_layouts),
            }
        )
        for layout_index, layout in enumerate(master.slide_layouts):
            placeholders = []
            for placeholder in layout.placeholders:
                placeholders.append(
                    {
                        "idx": int(placeholder.placeholder_format.idx),
                        "name": placeholder.name,
                        "type": _enum_name(placeholder.placeholder_format.type),
                    }
                )
            layouts.append(
                {
                    "index": layout_index,
                    "master_index": master_index,
                    "master_name": master.name or f"Master {master_index + 1}",
                    "name": layout.name or f"Layout {layout_index + 1}",
                    "part": str(layout.part.partname),
                    "placeholders": placeholders,
                }
            )
    return masters, layouts, themes


def _infer_role(slide: dict[str, Any], index: int, total: int) -> str:
    raw = slide["raw"]
    for key in ("layout_type", "role", "kind", "type"):
        value = _norm(raw.get(key, ""))
        for role in ("title", "section", "comparison", "content", "closing"):
            if value == role or value in {_norm(item) for item in ROLE_KEYWORDS[role]}:
                return role
    title = _norm(slide["title"])
    if index == total and _contains_any(title, CLOSING_WORDS):
        return "closing"
    if _contains_any(title, SECTION_WORDS):
        return "section"
    if _contains_any(title, COMPARISON_WORDS):
        return "comparison"
    if index == 1 and not slide["bullets"]:
        return "title"
    return "content"


def _explicit_layout(value: Any, layouts: list[dict[str, Any]]) -> dict[str, Any] | None:
    if value is None or not str(value).strip():
        return None
    needle = _norm(value)
    exact = [row for row in layouts if _norm(row["name"]) == needle]
    if exact:
        return exact[0]
    partial = [row for row in layouts if needle in _norm(row["name"])]
    return partial[0] if partial else None


def _requested_layout(slide: dict[str, Any], index: int, total: int, layouts: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None, str]:
    raw = slide["raw"]
    explicit_value = raw.get("layout")
    explicit = _explicit_layout(explicit_value, layouts)
    if explicit:
        return "explicit", explicit, "outline.layout matched a template layout name"
    if explicit_value is not None and str(explicit_value).strip():
        hinted = _norm(explicit_value)
        matched_role = next(
            (role for role, words in ROLE_KEYWORDS.items() if hinted == role or hinted in {_norm(word) for word in words}),
            None,
        )
        if matched_role:
            return matched_role, None, "outline.layout matched a layout role"
        available = ", ".join(row["name"] for row in layouts)
        raise ValueError(f"unknown outline layout {explicit_value!r}; available layouts: {available}")
    return _infer_role(slide, index, total), None, "inferred from slide position, title, and bullet count"


def _layout_score(layout: dict[str, Any], role: str, slide: dict[str, Any]) -> tuple[int, str]:
    name = _norm(layout["name"])
    ph_types = [_norm(item["type"]) for item in layout["placeholders"]]
    has_title = any("title" in item for item in ph_types)
    has_subtitle = any("subtitle" in item for item in ph_types)
    body_count = sum("body" in item or "object" in item for item in ph_types)
    score = 0
    reasons: list[str] = []
    role_words = ROLE_KEYWORDS.get(role, ())
    if _contains_any(name, role_words):
        score += 120
        reasons.append(f"name matches {role}")
    if has_title:
        score += 20
    else:
        score -= 80
    if role == "title":
        if has_subtitle and body_count == 0:
            score += 50
            reasons.append("title plus subtitle placeholders")
        if body_count:
            score -= 35
    elif role == "section":
        if body_count <= 1:
            score += 20
    elif role == "comparison":
        if body_count >= 2:
            score += 70
            reasons.append("multiple body placeholders")
        elif body_count == 1:
            score += 10
    elif role == "content":
        if body_count:
            score += 45
            reasons.append("body placeholder available")
        if "blank" in name:
            score -= 60
    elif role == "closing":
        if body_count == 0:
            score += 15
    if slide["bullets"] and body_count:
        score += 15
    if "blank" in name and role != "content":
        score -= 40
    score -= int(layout["index"])
    return score, "; ".join(reasons) or "best placeholder and name match"


def _select_layout(layouts: list[dict[str, Any]], role: str, slide: dict[str, Any], explicit: dict[str, Any] | None, reason: str) -> tuple[dict[str, Any], int, str]:
    if explicit:
        return explicit, 10000, reason
    scored = [(_layout_score(row, role, slide), row) for row in layouts]
    (score, detail), selected = max(scored, key=lambda item: (item[0][0], -item[1]["index"]))
    return selected, score, f"{reason}; {detail}"


def _placeholder_kind(placeholder: Any) -> str:
    kind = _enum_name(placeholder.placeholder_format.type)
    if "TITLE" in kind:
        return "title"
    if "SUBTITLE" in kind:
        return "subtitle"
    if "BODY" in kind or "OBJECT" in kind:
        return "body"
    return "other"


def _set_paragraphs(text_frame: Any, lines: list[str]) -> None:
    text_frame.clear()
    for index, line in enumerate(lines):
        paragraph = text_frame.paragraphs[0] if index == 0 else text_frame.add_paragraph()
        paragraph.text = line


def _add_fallback_textbox(slide: Any, prs: Any, title: str, bullets: list[str], has_title: bool, has_body: bool) -> list[dict[str, Any]]:
    added: list[dict[str, Any]] = []
    margin = Inches(0.7)
    if not has_title:
        box = slide.shapes.add_textbox(margin, Inches(0.45), prs.slide_width - margin * 2, Inches(0.9))
        box.name = "Adapted Title"
        box.text_frame.word_wrap = True
        box.text_frame.auto_size = MSO_AUTO_SIZE.NONE
        box.text_frame.text = title
        added.append({"kind": "title", "name": box.name})
    if bullets and not has_body:
        top = Inches(1.65 if has_title else 1.55)
        box = slide.shapes.add_textbox(margin, top, prs.slide_width - margin * 2, prs.slide_height - top - Inches(0.55))
        box.name = "Adapted Body"
        box.text_frame.word_wrap = True
        box.text_frame.auto_size = MSO_AUTO_SIZE.NONE
        _set_paragraphs(box.text_frame, bullets)
        added.append({"kind": "body", "name": box.name})
    return added


def _fill_slide(prs: Any, layout: dict[str, Any], slide_data: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    layout_obj = prs.slide_masters[layout["master_index"]].slide_layouts[layout["index"]]
    slide = prs.slides.add_slide(layout_obj)
    placeholders: dict[str, Any] = {}
    body_placeholders: list[Any] = []
    for placeholder in slide.placeholders:
        kind = _placeholder_kind(placeholder)
        if kind == "body":
            body_placeholders.append(placeholder)
        if kind not in placeholders:
            placeholders[kind] = placeholder

    used: dict[str, Any] = {"title": None, "subtitle": None, "body": None, "bodies": []}
    if "title" in placeholders:
        _set_paragraphs(placeholders["title"].text_frame, [slide_data["title"]])
        used["title"] = {"idx": int(placeholders["title"].placeholder_format.idx), "name": placeholders["title"].name}
    subtitle = slide_data["raw"].get("subtitle")
    if "subtitle" in placeholders and subtitle:
        _set_paragraphs(placeholders["subtitle"].text_frame, [str(subtitle)])
        used["subtitle"] = {"idx": int(placeholders["subtitle"].placeholder_format.idx), "name": placeholders["subtitle"].name}
    if body_placeholders and slide_data["bullets"]:
        per_body = math.ceil(len(slide_data["bullets"]) / len(body_placeholders))
        chunks = [slide_data["bullets"][offset : offset + per_body] for offset in range(0, len(slide_data["bullets"]), per_body)]
        for placeholder, chunk in zip(body_placeholders, chunks):
            _set_paragraphs(placeholder.text_frame, chunk)
            used["bodies"].append({"idx": int(placeholder.placeholder_format.idx), "name": placeholder.name})
        used["body"] = used["bodies"][0]

    fallback = _add_fallback_textbox(
        slide,
        prs,
        slide_data["title"],
        slide_data["bullets"],
        has_title="title" in placeholders,
        has_body="body" in placeholders,
    )
    if slide_data["notes"]:
        slide.notes_slide.notes_text_frame.text = slide_data["notes"]
    return slide, {"placeholders": used, "fallback_textboxes": fallback}


def _safe_shape_type(shape: Any) -> Any:
    try:
        return shape.shape_type
    except NotImplementedError:
        return {
            qn("p:sp"): MSO_SHAPE_TYPE.AUTO_SHAPE,
            qn("p:grpSp"): MSO_SHAPE_TYPE.GROUP,
            qn("p:pic"): MSO_SHAPE_TYPE.PICTURE,
            qn("p:cxnSp"): MSO_SHAPE_TYPE.LINE,
        }.get(shape._element.tag)


def _iter_shapes(shapes: Iterable[Any]) -> Iterable[Any]:
    for shape in shapes:
        yield shape
        if _safe_shape_type(shape) == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shapes(shape.shapes)


def _slide_text(slide: Any) -> str:
    parts = []
    for shape in _iter_shapes(slide.shapes):
        if getattr(shape, "has_text_frame", False):
            parts.append(shape.text_frame.text)
    return "\n".join(parts)


def _norm_for_validation(value: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value)).replace("\v", " ")).strip()


def validate_presentation(pptx_path: str | pathlib.Path, expected_slides: list[dict[str, Any]]) -> dict[str, Any]:
    """Reopen a PPTX and verify slide count plus every expected text item."""

    prs = Presentation(pathlib.Path(pptx_path))
    expected = _coerce_slides({"slides": expected_slides})
    missing: list[str] = []
    missing_notes: list[str] = []
    leftovers: list[str] = []
    for index, slide in enumerate(prs.slides, start=1):
        text = _norm_for_validation(_slide_text(slide))
        lowered = text.casefold()
        for prompt in PLACEHOLDER_PROMPTS:
            if prompt in lowered:
                leftovers.append(f"slide {index}: {prompt}")
        if index > len(expected):
            continue
        wanted = expected[index - 1]
        required = [wanted["title"], *wanted["bullets"]]
        for item in required:
            normalized = _norm_for_validation(item)
            if normalized and normalized.casefold() not in lowered:
                missing.append(f"slide {index}: {item}")
        if wanted["notes"]:
            notes = _norm_for_validation(slide.notes_slide.notes_text_frame.text)
            if _norm_for_validation(wanted["notes"]).casefold() not in notes.casefold():
                missing_notes.append(f"slide {index}: {wanted['notes']}")
    for wanted in expected[len(prs.slides) :]:
        for item in [wanted["title"], *wanted["bullets"]]:
            if _norm_for_validation(item):
                missing.append(f"slide {wanted['index']}: {item}")
    slide_count_ok = len(prs.slides) == len(expected)
    text_ok = not missing and not missing_notes and not leftovers
    return {
        "slide_count_ok": slide_count_ok,
        "text_ok": text_ok,
        "expected_slides": len(expected),
        "actual_slides": len(prs.slides),
        "missing_text": missing,
        "missing_notes": missing_notes,
        "leftover_placeholders": leftovers,
    }


def _part_hashes(path: pathlib.Path) -> dict[str, dict[str, str]]:
    prefixes = ("ppt/theme/", "ppt/slideMasters/", "ppt/slideLayouts/")
    result: dict[str, dict[str, str]] = {prefix: {} for prefix in prefixes}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            for prefix in prefixes:
                if name.startswith(prefix) and name.endswith(".xml"):
                    result[prefix][name] = sha256(archive.read(name)).hexdigest()
    return result


def _pillow_hex(value: Any, default: str = "000000") -> str:
    text = str(value or "").strip().lstrip("#")
    return "#" + (text.upper() if re.fullmatch(r"[0-9A-Fa-f]{6}", text) else default.upper())


def _color_rgb(color_format: Any, theme: dict[str, Any], default: str) -> str:
    try:
        color_type = _enum_name(color_format.type)
        if color_type == "RGB":
            return _pillow_hex(color_format.rgb, default)
        if color_type == "SCHEME":
            key = THEME_ENUM_TO_KEY.get(_enum_name(color_format.theme_color), "")
            return _pillow_hex(theme.get("colors", {}).get(key), default)
    except (AttributeError, ValueError, TypeError):
        pass
    return _pillow_hex(default)


def _font_path(name: str, text: str) -> str | None:
    candidates = [name]
    if re.search(r"[\u3400-\u9fff]", text):
        candidates.extend(["msyh.ttc", "simsun.ttc", "NotoSansCJK-Regular.ttc"])
    candidates.extend(["arial.ttf", "DejaVuSans.ttf"])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            ImageFont.truetype(candidate, 20)
            return candidate
        except OSError:
            continue
    return None


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        current = ""
        for token in re.findall(r"\S+\s*", paragraph):
            if draw.textlength(current + token, font=font) <= width:
                current += token
                continue
            if current:
                lines.append(current.rstrip())
            current = token
        lines.append(current.rstrip())
    return lines or [""]


def _shape_box(shape: Any, scale_x: float, scale_y: float) -> tuple[int, int, int, int]:
    return (
        int(shape.left * scale_x),
        int(shape.top * scale_y),
        int((shape.left + shape.width) * scale_x),
        int((shape.top + shape.height) * scale_y),
    )


def _draw_shape(draw: ImageDraw.ImageDraw, shape: Any, scale_x: float, scale_y: float, theme: dict[str, Any], slide: Any) -> None:
    box = _shape_box(shape, scale_x, scale_y)
    if box[2] <= box[0] or box[3] <= box[1]:
        return
    fill = None
    line = None
    try:
        if shape.fill.type is not None and int(shape.fill.type) == 1:
            fill = _color_rgb(shape.fill.fore_color, theme, "FFFFFF")
    except (AttributeError, ValueError, TypeError):
        pass
    try:
        if shape.line.fill.type is not None and int(shape.line.fill.type) == 1:
            line = _color_rgb(shape.line.color, theme, "000000")
    except (AttributeError, ValueError, TypeError):
        pass
    shape_type = _safe_shape_type(shape)
    if shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
        if fill:
            try:
                auto_type = _enum_name(shape.auto_shape_type)
            except ValueError:
                auto_type = "RECTANGLE"
            if "ROUNDED" in auto_type:
                draw.rounded_rectangle(box, radius=12, fill=fill, outline=line, width=2)
            elif "OVAL" in auto_type:
                draw.ellipse(box, fill=fill, outline=line, width=2)
            else:
                draw.rectangle(box, fill=fill, outline=line, width=2)
        elif line:
            draw.rectangle(box, outline=line, width=2)
    elif shape_type == MSO_SHAPE_TYPE.LINE:
        draw.line((box[0], box[1], box[2], box[3]), fill=line or _pillow_hex("000000"), width=2)
    elif shape_type == MSO_SHAPE_TYPE.PICTURE:
        try:
            image = Image.open(io.BytesIO(shape.image.blob)).convert("RGB")
            image = image.resize((box[2] - box[0], box[3] - box[1]))
            draw._image.paste(image, (box[0], box[1]))
        except (AttributeError, OSError, ValueError):
            draw.rectangle(box, fill=_pillow_hex("E5E7EB"), outline=_pillow_hex("9CA3AF"), width=2)
    if not getattr(shape, "has_text_frame", False) or not shape.text_frame.text.strip():
        return
    tf = shape.text_frame
    first_run = next((run for paragraph in tf.paragraphs for run in paragraph.runs), None)
    placeholder_kind = _placeholder_kind(shape) if shape.is_placeholder else ""
    family = theme.get("major_font" if placeholder_kind == "title" else "minor_font", {}).get("latin", "")
    font_size = first_run.font.size.pt if first_run is not None and first_run.font.size else (30 if placeholder_kind == "title" else 20)
    font_size = max(10, int(font_size * scale_y * 12700))
    font_name = first_run.font.name if first_run is not None and first_run.font.name else family
    font_path = _font_path(font_name or "", tf.text)
    font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()
    default_text = theme.get("colors", {}).get("dk1", "172033")
    color = _color_rgb(first_run.font.color, theme, default_text) if first_run is not None else _pillow_hex(default_text)
    margin_left = int(tf.margin_left * scale_x)
    margin_right = int(tf.margin_right * scale_x)
    margin_top = int(tf.margin_top * scale_y)
    available = max(20, box[2] - box[0] - margin_left - margin_right)
    y = box[1] + margin_top
    line_height = int(font_size * 1.28)
    for paragraph_index, paragraph in enumerate(tf.paragraphs):
        text = paragraph.text
        if not text:
            continue
        if placeholder_kind == "body":
            text = "• " + text
        for line_text in _wrap_text(draw, text, font, available):
            align = paragraph.alignment
            x = box[0] + margin_left
            if align == PP_ALIGN.CENTER:
                x = box[0] + (box[2] - box[0] - draw.textlength(line_text, font=font)) // 2
            elif align == PP_ALIGN.RIGHT:
                x = box[2] - margin_right - int(draw.textlength(line_text, font=font))
            draw.text((x, y), line_text, fill=color, font=font)
            y += line_height
        y += max(2, line_height // 5)


def _render_preview(slide: Any, prs: Any, theme: dict[str, Any], path: pathlib.Path) -> tuple[int, int]:
    width = 1280
    scale_x = width / prs.slide_width
    height = max(1, round(prs.slide_height * scale_x))
    background = theme.get("colors", {}).get("lt1", "FFFFFF")
    image = Image.new("RGB", (width, height), "#" + background.lstrip("#"))
    draw = ImageDraw.Draw(image)
    master = slide.slide_layout.slide_master
    for shape in _iter_shapes(master.shapes):
        if not shape.is_placeholder:
            _draw_shape(draw, shape, scale_x, scale_x, theme, slide)
    for shape in _iter_shapes(slide.slide_layout.shapes):
        if not shape.is_placeholder:
            _draw_shape(draw, shape, scale_x, scale_x, theme, slide)
    for shape in _iter_shapes(slide.shapes):
        _draw_shape(draw, shape, scale_x, scale_x, theme, slide)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return image.size


def _write_preview_html(path: pathlib.Path, title: str, rows: list[dict[str, Any]]) -> None:
    sections = []
    for row in rows:
        bullets = "".join(f"<li>{html.escape(item)}</li>" for item in row["bullets"])
        sections.append(
            "<section>"
            f"<h2>{html.escape(row['title'])}</h2>"
            f"<p class=\"layout\">Layout: {html.escape(row['layout_name'])}</p>"
            f"<img src=\"{html.escape(row['preview'])}\" alt=\"{html.escape(row['title'])}\">"
            f"<ul>{bullets}</ul>"
            "</section>"
        )
    document = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font:16px system-ui;max-width:1100px;margin:30px auto;padding:0 20px}"
        "img{max-width:100%;border:1px solid #ddd}section{margin:30px 0}.layout{color:#64748b}</style>"
        f"</head><body><h1>{html.escape(title)}</h1>{''.join(sections)}</body></html>"
    )
    path.write_text(document, encoding="utf-8")


def _remove_template_slides(prs: Any) -> None:
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def generate_ppt_from_template(
    template_path: str | pathlib.Path,
    outline_path: str | pathlib.Path,
    output_dir: str | pathlib.Path,
) -> dict[str, Any]:
    """Generate a new template-backed deck, layout mapping, and PNG previews."""

    template_path = pathlib.Path(template_path)
    outline_path = pathlib.Path(outline_path)
    output_dir = pathlib.Path(output_dir)
    if not template_path.is_file():
        raise FileNotFoundError(f"template PPTX not found: {template_path}")
    if template_path.suffix.casefold() != ".pptx":
        raise ValueError("template must be a .pptx file")
    output_dir.mkdir(parents=True, exist_ok=True)
    pptx_path = output_dir / "slides.pptx"
    if pptx_path.resolve() == template_path.resolve():
        raise ValueError("output PPTX would overwrite the template; choose another output directory")

    outline = _load_outline(outline_path)
    slides = _coerce_slides(outline)
    prs = Presentation(template_path)
    masters, layouts, themes = _inventory_template(prs)
    if not layouts:
        raise ValueError("template contains no slide layouts")
    theme = themes[0] if themes else {"part": "", "colors": {}, "major_font": {}, "minor_font": {}}
    before_hashes = _part_hashes(template_path)
    _remove_template_slides(prs)

    mapping_rows: list[dict[str, Any]] = []
    output_rows: list[dict[str, Any]] = []
    for index, slide_data in enumerate(slides, start=1):
        role, explicit, reason = _requested_layout(slide_data, index, len(slides), layouts)
        layout, score, selection_reason = _select_layout(layouts, role, slide_data, explicit, reason)
        slide, filled = _fill_slide(prs, layout, slide_data)
        preview_rel = pathlib.Path("previews") / f"slide-{index:02d}.png"
        row = {
            "slide": index,
            "title": slide_data["title"],
            "bullets": slide_data["bullets"],
            "notes": slide_data["notes"],
            "role": role,
            "layout_name": layout["name"],
            "layout_index": layout["index"],
            "master_index": layout["master_index"],
            "master_name": layout["master_name"],
            "score": score,
            "selection_reason": selection_reason,
            "explicit_layout": explicit is not None,
            **filled,
            "preview": preview_rel.as_posix(),
        }
        mapping_rows.append(row)
        output_rows.append(dict(row))

    prs.save(pptx_path)
    validation = validate_presentation(pptx_path, slides)
    after_hashes = _part_hashes(pptx_path)
    template_preserved = all(
        after_hashes[prefix].get(name) == digest
        for prefix, parts in before_hashes.items()
        for name, digest in parts.items()
    )

    reopened = Presentation(pptx_path)
    preview_sizes = []
    for index, slide in enumerate(reopened.slides, start=1):
        preview_path = output_dir / "previews" / f"slide-{index:02d}.png"
        preview_sizes.append({"slide": index, "width": 1280, "height": 0, "path": f"previews/slide-{index:02d}.png"})
        size = _render_preview(slide, reopened, theme, preview_path)
        preview_sizes[-1]["width"], preview_sizes[-1]["height"] = size

    title = str(outline.get("title", "Research Presentation"))
    _write_preview_html(output_dir / "preview.html", title, output_rows)
    mapping = {
        "template": {
            "path": str(template_path),
            "slide_width": prs.slide_width,
            "slide_height": prs.slide_height,
            "source_slides_removed": True,
        },
        "theme": theme,
        "themes": themes,
        "masters": masters,
        "layouts": layouts,
        "slides": mapping_rows,
        "validation": validation,
        "template_parts_preserved": template_preserved,
        "preview_renderer": "template-aware-pillow",
    }
    atomic_write_json(output_dir / "layout_mapping.json", mapping)

    uncertainty = []
    if not validation["slide_count_ok"]:
        uncertainty.append("PPTX slide count validation failed")
    if not validation["text_ok"]:
        uncertainty.append("PPTX text validation failed")
    if not template_preserved:
        uncertainty.append("Template theme/master/layout parts changed during generation")
    result = build_result(
        case_id=outline_path.stem,
        status="success" if not uncertainty else "partial",
        outputs={
            "pptx_path": "slides.pptx",
            "layout_mapping_path": "layout_mapping.json",
            "preview_path": "preview.html",
            "slides": output_rows,
        },
        evidence=[{"path": str(template_path), "quote": f"layouts={len(layouts)}, masters={len(masters)}"}]
        + [{"path": str(outline_path), "quote": json.dumps(slide["raw"], ensure_ascii=False)} for slide in slides],
        uncertainty=uncertainty,
        changes=[
            {
                "slide": row["slide"],
                "layout": row["layout_name"],
                "master": row["master_name"],
                "reason": row["selection_reason"],
            }
            for row in mapping_rows
        ],
        metrics={
            "outline_slides": len(outline.get("slides", [])),
            "slides": len(reopened.slides),
            "layouts": len(layouts),
            "masters": len(masters),
            "previews": len(preview_sizes),
            "slide_count_ok": validation["slide_count_ok"],
            "text_ok": validation["text_ok"],
            "template_preserved": template_preserved,
            "missing_text": len(validation["missing_text"]),
            "missing_notes": len(validation["missing_notes"]),
            "leftover_placeholders": len(validation["leftover_placeholders"]),
        },
    )
    validate_result(result, required_outputs=("pptx_path", "layout_mapping_path", "preview_path", "slides"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def adapt_ppt_template(
    template_path: str | pathlib.Path,
    outline_path: str | pathlib.Path,
    output_dir: str | pathlib.Path,
) -> dict[str, Any]:
    """Alias for :func:`generate_ppt_from_template`."""

    return generate_ppt_from_template(template_path, outline_path, output_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Adapt an outline to an existing PPTX template")
    parser.add_argument("--template", required=True)
    parser.add_argument("--outline", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = generate_ppt_from_template(args.template, args.outline, args.output_dir)
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
