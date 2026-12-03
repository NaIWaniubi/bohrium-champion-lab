import json
import pathlib

import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn

from engine.word_deep import WordDeepError, extract_deep_targets, main


def _add_text_box(paragraph, text: str, *, highlighted: bool = False) -> None:
    run = paragraph.add_run()
    pict = OxmlElement("w:pict")
    shape = parse_xml(
        '<v:shape xmlns:v="urn:schemas-microsoft-com:vml" '
        'id="deep-textbox" style="width:120pt;height:60pt"/>'
    )
    text_box = parse_xml('<v:textbox xmlns:v="urn:schemas-microsoft-com:vml"/>')
    content = OxmlElement("w:txbxContent")
    text_paragraph = OxmlElement("w:p")
    text_run = OxmlElement("w:r")
    if highlighted:
        r_pr = OxmlElement("w:rPr")
        highlight = OxmlElement("w:highlight")
        highlight.set(qn("w:val"), "yellow")
        r_pr.append(highlight)
        text_run.append(r_pr)
    text_element = OxmlElement("w:t")
    text_element.text = text
    text_run.append(text_element)
    text_paragraph.append(text_run)
    content.append(text_paragraph)
    text_box.append(content)
    shape.append(text_box)
    pict.append(shape)
    run._r.append(pict)


def _append_revision(paragraph, kind: str, text: str, revision_id: int, author: str) -> None:
    wrapper = OxmlElement(f"w:{kind}")
    wrapper.set(qn("w:id"), str(revision_id))
    wrapper.set(qn("w:author"), author)
    wrapper.set(qn("w:date"), "2026-12-03T10:00:00Z")
    run = OxmlElement("w:r")
    text_element = OxmlElement("w:delText" if kind == "del" else "w:t")
    text_element.text = text
    run.append(text_element)
    wrapper.append(run)
    paragraph._p.append(wrapper)


def test_deep_targets_run_highlight_comment_and_numbering(tmp_path: pathlib.Path):
    doc = Document()
    doc.add_paragraph("Plain body text is not a target.")
    paragraph = doc.add_paragraph(style="List Number")
    paragraph.add_run("E01 ")
    highlighted = paragraph.add_run("yellow evidence")
    highlighted.font.highlight_color = WD_COLOR_INDEX.YELLOW
    paragraph.add_run(" tail")
    doc.add_comment(highlighted, text="Check this evidence", author="Reviewer", initials="RV")
    path = tmp_path / "highlight.docx"
    doc.save(path)

    rows = extract_deep_targets(path)

    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == "E01"
    assert row["target_id"] == "E01"
    assert row["original"] == "E01 yellow evidence tail"
    assert row["paragraph_index"] == 1
    assert row["run_index"] == 0
    assert row["highlighted"] is True
    assert row["highlight"]["run_indices"] == [1]
    assert row["runs"][1]["highlight_color"] == "yellow"
    assert row["comments"][0]["text"] == "Check this evidence"
    assert row["comments"][0]["author"] == "Reviewer"
    assert row["comments"][0]["run_indices"] == [1]
    assert row["numbered"] is True
    assert row["numbering"]["level"] == 0
    assert row["numbering"]["label"] == "1."


def test_deep_targets_table_position_and_plain_cell(tmp_path: pathlib.Path):
    doc = Document()
    doc.add_paragraph("Intro")
    table = doc.add_table(rows=1, cols=2)
    target = table.cell(0, 0).paragraphs[0]
    target.add_run("E02 table evidence").font.highlight_color = WD_COLOR_INDEX.YELLOW
    table.cell(0, 1).paragraphs[0].add_run("plain table cell")
    path = tmp_path / "table.docx"
    doc.save(path)

    rows = extract_deep_targets(path)
    by_id = {row["id"]: row for row in rows}

    assert "Intro" not in by_id
    assert by_id["E02"]["original"] == "E02 table evidence"
    assert by_id["E02"]["table"] == {
        "table_index": 0,
        "row_index": 0,
        "cell_index": 0,
        "paragraph_index": 0,
        "depth": 1,
        "path": [{"table_index": 0, "row_index": 0, "cell_index": 0}],
    }
    plain_id = "T01R01C02P01"
    assert by_id[plain_id]["original"] == "plain table cell"
    assert by_id[plain_id]["table"]["cell_index"] == 1
    assert by_id[plain_id]["text_box"] is None


def test_deep_targets_text_box_position_and_highlight(tmp_path: pathlib.Path):
    doc = Document()
    doc.add_paragraph("Intro")
    paragraph = doc.add_paragraph()
    _add_text_box(paragraph, "E03 text box evidence", highlighted=True)
    path = tmp_path / "textbox.docx"
    doc.save(path)

    rows = extract_deep_targets(path)

    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == "E03"
    assert row["original"] == "E03 text box evidence"
    assert row["highlighted"] is True
    assert row["table"] is None
    assert row["text_box"]["text_box_index"] == 0
    assert row["text_box"]["paragraph_index"] == 0
    assert row["text_box"]["shape"]["shape_id"] == "deep-textbox"
    assert row["location"]["type"] == "text_box"


def test_deep_targets_tracked_insertions_and_deletions(tmp_path: pathlib.Path):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run("E04 before ")
    _append_revision(paragraph, "ins", "added ", 7, "Editor")
    paragraph.add_run("after ")
    _append_revision(paragraph, "del", "removed", 8, "Editor")
    path = tmp_path / "revisions.docx"
    doc.save(path)

    rows = extract_deep_targets(path)

    assert len(rows) == 1
    row = rows[0]
    assert row["original"] == "E04 before added after"
    assert row["all_revision_text"] == "E04 before added after removed"
    assert row["original_view_text"] == "E04 before after removed"
    assert [revision["type"] for revision in row["revisions"]] == ["insertion", "deletion"]
    assert row["revisions"][0]["run_indices"] == [1]
    assert row["revisions"][0]["text"] == "added "
    assert row["revisions"][1]["run_indices"] == [3]
    assert row["revisions"][1]["text"] == "removed"
    assert row["runs"][3]["included_in_final"] is False


def test_cli_outputs_json_and_reports_errors(tmp_path: pathlib.Path, capsys):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run("E05 cli").font.highlight_color = WD_COLOR_INDEX.YELLOW
    path = tmp_path / "cli.docx"
    doc.save(path)

    assert main([str(path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["id"] == "E05"

    assert main([str(tmp_path / "missing.docx")]) == 2
    assert "file not found" in capsys.readouterr().err

    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip package")
    with pytest.raises(WordDeepError, match="cannot open DOCX"):
        extract_deep_targets(bad)

    text_file = tmp_path / "bad.txt"
    text_file.write_text("x", encoding="utf-8")
    with pytest.raises(WordDeepError, match="unsupported file type"):
        extract_deep_targets(text_file)
