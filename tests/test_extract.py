import pathlib

from engine.extract import ExtractionError, extract_text


def test_extract_plain_and_json(tmp_path: pathlib.Path):
    txt = tmp_path / "note.txt"
    txt.write_text("hello world", encoding="utf-8")
    assert extract_text(txt, ocr=False)["text"] == "hello world"

    js = tmp_path / "data.json"
    js.write_text('{"a": 1}', encoding="utf-8")
    assert extract_text(js, ocr=False)["method"] == "json"


def test_extract_pdf_docx_xlsx_pptx(tmp_path: pathlib.Path):
    import pymupdf
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    from pptx.util import Inches, Pt

    pdf = tmp_path / "paper.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Quantum retrieval evidence")
    doc.save(pdf)
    doc.close()
    assert "Quantum retrieval evidence" in extract_text(pdf, ocr=False)["text"]

    docx = tmp_path / "paper.docx"
    d = Document()
    d.add_paragraph("Document paragraph")
    d.save(docx)
    assert "Document paragraph" in extract_text(docx, ocr=False)["text"]

    xlsx = tmp_path / "table.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Results"
    ws.append(["metric", "value"])
    ws.append(["recall", 1.0])
    wb.save(xlsx)
    assert "recall" in extract_text(xlsx, ocr=False)["text"]

    pptx = tmp_path / "slides.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = "Slide evidence"
    prs.save(pptx)
    assert "Slide evidence" in extract_text(pptx, ocr=False)["text"]


def test_unsupported_file(tmp_path: pathlib.Path):
    path = tmp_path / "blob.unknown"
    path.write_bytes(b"abc")
    try:
        extract_text(path, ocr=False)
    except ExtractionError:
        pass
    else:
        raise AssertionError("expected ExtractionError")
