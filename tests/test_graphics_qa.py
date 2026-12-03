import pathlib

import pymupdf
from PIL import Image

from engine.graphics_qa import inspect_graphics


def test_inspect_png_svg_pdf_and_series(tmp_path: pathlib.Path):
    png1 = tmp_path / "a.png"
    png2 = tmp_path / "b.png"
    Image.new("RGB", (800, 600), "white").save(png1)
    Image.new("RGB", (800, 600), "white").save(png2)
    svg = tmp_path / "a.svg"
    svg.write_text("<svg xmlns='http://www.w3.org/2000/svg' width='800' height='600'><text x='10' y='20'>A</text></svg>", encoding="utf-8")
    pdf = tmp_path / "a.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=600)
    page.insert_text((72, 72), "Figure A")
    doc.save(pdf)
    doc.close()
    report = inspect_graphics([png1, png2, svg, pdf], require_same_size=True)
    assert report["ok"] is True
    assert len(report["files"]) == 4

    Image.new("RGB", (640, 480), "white").save(png2)
    report = inspect_graphics([png1, png2], require_same_size=True)
    assert report["ok"] is False
    assert any("size mismatch" in error for error in report["errors"])
