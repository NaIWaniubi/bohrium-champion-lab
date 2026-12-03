from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches

from engine.ppt_template import generate_ppt_from_template, validate_presentation


A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_template(path: pathlib.Path) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    names = {
        0: "Cover Title",
        1: "Title and Content",
        2: "Section Divider",
        3: "Comparison Two Content",
        5: "Closing Thanks",
    }
    for index, name in names.items():
        prs.slide_layouts[index].name = name

    marker = parse_xml(
        f'<p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}">'
        '<p:nvSpPr><p:cNvPr id="900" name="Template Brand Marker"/>'
        '<p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="11100000" y="0"/>'
        '<a:ext cx="1090000" cy="180000"/></a:xfrm>'
        '<a:solidFill><a:schemeClr val="accent1"/></a:solidFill>'
        '<a:ln><a:noFill/></a:ln></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
    )
    prs.slide_masters[0].shapes._spTree.append(marker)
    prs.save(path)

    with ZipFile(path) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    rewritten = []
    for info, data in entries:
        if info.filename.startswith("ppt/theme/") and info.filename.endswith(".xml"):
            root = etree.fromstring(data)
            ns = {"a": A_NS}
            accent = root.find(".//a:clrScheme/a:accent1", ns)
            assert accent is not None
            for child in list(accent):
                accent.remove(child)
            etree.SubElement(accent, qn("a:srgbClr")).set("val", "C4512D")
            for xpath, latin, east_asian in (
                (".//a:fontScheme/a:majorFont/a:latin", "Template Major", "模板主字体"),
                (".//a:fontScheme/a:minorFont/a:latin", "Template Minor", "模板正文字体"),
            ):
                node = root.find(xpath, ns)
                assert node is not None
                node.set("typeface", latin)
                parent = node.getparent()
                ea = parent.find("a:ea", ns)
                if ea is None:
                    ea = etree.SubElement(parent, qn("a:ea"))
                ea.set("typeface", east_asian)
            data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        rewritten.append((info, data))
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for info, data in rewritten:
            archive.writestr(info, data)


def _write_outline(path: pathlib.Path, slides: list[dict], title: str = "Template Talk") -> None:
    path.write_text(json.dumps({"title": title, "slides": slides}, ensure_ascii=False), encoding="utf-8")


def _part_bytes(path: pathlib.Path, prefix: str) -> dict[str, bytes]:
    with ZipFile(path) as archive:
        return {
            name: archive.read(name)
            for name in archive.namelist()
            if name.startswith(prefix)
        }


def test_generate_from_synthetic_template_preserves_theme_and_master(tmp_path: pathlib.Path):
    template = tmp_path / "template.pptx"
    outline = tmp_path / "outline.json"
    output_dir = tmp_path / "out"
    _make_template(template)
    template_hash = _sha256(template)
    slides = [
        {"title": "Opening", "bullets": []},
        {"title": "Chapter One", "bullets": []},
        {"title": "Comparison", "bullets": ["Option A", "Option B"]},
        {"title": "Thank You", "bullets": []},
    ]
    _write_outline(outline, slides)

    result = generate_ppt_from_template(template, outline, output_dir)

    assert result["status"] == "success"
    assert result["metrics"]["slides"] == 4
    assert result["metrics"]["slide_count_ok"] is True
    assert result["metrics"]["text_ok"] is True
    assert result["metrics"]["template_preserved"] is True
    assert _sha256(template) == template_hash

    mapping_path = output_dir / result["outputs"]["layout_mapping_path"]
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    assert [row["layout_name"] for row in mapping["slides"]] == [
        "Cover Title",
        "Section Divider",
        "Comparison Two Content",
        "Closing Thanks",
    ]
    assert mapping["theme"]["colors"]["accent1"] == "C4512D"
    assert mapping["theme"]["major_font"]["latin"] == "Template Major"
    assert mapping["theme"]["minor_font"]["east_asian"] == "模板正文字体"
    assert len(mapping["layouts"]) >= 6
    assert len(mapping["masters"]) == 1

    pptx_path = output_dir / result["outputs"]["pptx_path"]
    assert _part_bytes(template, "ppt/theme/") == _part_bytes(pptx_path, "ppt/theme/")
    assert _part_bytes(template, "ppt/slideMasters/") == _part_bytes(pptx_path, "ppt/slideMasters/")
    assert _part_bytes(template, "ppt/slideLayouts/") == _part_bytes(pptx_path, "ppt/slideLayouts/")

    reopened = Presentation(pptx_path)
    assert len(reopened.slides) == 4
    assert [slide.shapes.title.text for slide in reopened.slides] == [row["title"] for row in slides]
    assert reopened.slides[2].placeholders[1].text == "Option A"
    assert reopened.slides[2].placeholders[2].text == "Option B"

    for index in range(1, 5):
        preview = output_dir / "previews" / f"slide-{index:02d}.png"
        assert preview.is_file()
        with Image.open(preview) as image:
            assert image.size == (1280, 720)
            image.load()
            if index == 1:
                assert image.getpixel((1200, 10)) == (196, 81, 45)
    assert (output_dir / result["outputs"]["preview_path"]).is_file()


def test_explicit_layout_fills_placeholders_without_overriding_theme(tmp_path: pathlib.Path):
    template = tmp_path / "template.pptx"
    outline = tmp_path / "outline.json"
    output_dir = tmp_path / "out"
    _make_template(template)
    _write_outline(
        outline,
        [
            {
                "title": "Explicit layout",
                "bullets": ["First point", "Second point"],
                "layout": "Title and Content",
                "notes": "Speaker notes survive adaptation",
            }
        ],
    )

    result = generate_ppt_from_template(template, outline, output_dir)

    assert result["status"] == "success"
    row = result["outputs"]["slides"][0]
    assert row["layout_name"] == "Title and Content"
    assert row["explicit_layout"] is True
    assert row["placeholders"]["title"] is not None
    assert row["placeholders"]["body"] is not None

    deck = Presentation(output_dir / "slides.pptx")
    slide = deck.slides[0]
    assert slide.shapes.title.text == "Explicit layout"
    assert slide.placeholders[1].text == "First point\nSecond point"
    assert slide.notes_slide.notes_text_frame.text == "Speaker notes survive adaptation"
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                assert run.font.name is None
                assert run.font.color.type is None


def test_validate_presentation_detects_count_and_text_mismatches(tmp_path: pathlib.Path):
    template = tmp_path / "template.pptx"
    outline = tmp_path / "outline.json"
    output_dir = tmp_path / "out"
    _make_template(template)
    _write_outline(outline, [{"title": "Actual title", "bullets": ["Actual point"]}])
    generate_ppt_from_template(template, outline, output_dir)

    validation = validate_presentation(
        output_dir / "slides.pptx",
        [
            {"title": "Missing title", "bullets": ["Missing point"]},
            {"title": "Extra slide", "bullets": []},
        ],
    )

    assert validation["slide_count_ok"] is False
    assert validation["text_ok"] is False
    assert validation["expected_slides"] == 2
    assert validation["actual_slides"] == 1
    assert any("Missing title" in item for item in validation["missing_text"])
    assert any("Missing point" in item for item in validation["missing_text"])


def test_invalid_inputs_and_template_overwrite_are_rejected(tmp_path: pathlib.Path):
    template = tmp_path / "template.pptx"
    outline = tmp_path / "outline.json"
    _make_template(template)
    _write_outline(outline, [{"title": "Safe", "bullets": []}])

    with pytest.raises(FileNotFoundError):
        generate_ppt_from_template(tmp_path / "missing.pptx", outline, tmp_path / "out")

    bad_outline = tmp_path / "bad.json"
    bad_outline.write_text(json.dumps({"slides": "not-a-list"}), encoding="utf-8")
    with pytest.raises(ValueError, match="slides"):
        generate_ppt_from_template(template, bad_outline, tmp_path / "bad-out")

    same_dir = tmp_path / "same"
    same_dir.mkdir()
    same_template = same_dir / "slides.pptx"
    shutil.copyfile(template, same_template)
    with pytest.raises(ValueError, match="same as the template|overwrite"):
        generate_ppt_from_template(same_template, outline, same_dir)
