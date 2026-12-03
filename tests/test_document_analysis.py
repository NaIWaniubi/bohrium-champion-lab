import pathlib

import pymupdf

from engine.document_analysis import analyze_document


def test_document_analysis_formulas_and_pdf(tmp_path: pathlib.Path):
    pdf = tmp_path / "paper.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Energy formula $E = mc^2$ and invalid $x = {y$")
    doc.save(pdf)
    doc.close()
    result = analyze_document(pdf, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["formulas"] == 2
    assert result["metrics"]["unbalanced_formulas"] == 1
    assert (tmp_path / "out" / "document_analysis.json").is_file()
