"""Deterministic text and metadata extraction across research file types."""

from __future__ import annotations

import csv
import io
import json
import os
import pathlib
from typing import Any

PDF_SUFFIXES = {".pdf"}
OFFICE_SUFFIXES = {".docx", ".xlsx", ".pptx"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".xml", ".html"}


class ExtractionError(RuntimeError):
    pass


def _read_text(path: pathlib.Path) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ExtractionError(f"cannot decode text file: {path}")


def _safe_extract(fn, path: pathlib.Path):
    try:
        return fn(path)
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"{path.suffix.lower() or '(none)'} extraction failed: {type(exc).__name__}: {exc}") from exc


def _extract_pdf(path: pathlib.Path) -> tuple[list[str], dict[str, Any]]:
    try:
        import pymupdf
    except ImportError as exc:
        raise ExtractionError("pymupdf is required for PDF extraction") from exc
    pages: list[str] = []
    with pymupdf.open(path) as doc:
        metadata = {str(k): str(v) for k, v in (doc.metadata or {}).items() if v}
        for page in doc:
            pages.append(page.get_text("text"))
    return pages, metadata


def _extract_docx(path: pathlib.Path) -> tuple[list[str], dict[str, Any]]:
    try:
        from docx import Document
    except ImportError as exc:
        raise ExtractionError("python-docx is required for DOCX extraction") from exc
    doc = Document(path)
    lines: list[str] = []
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            lines.append(paragraph.text)
    for table in doc.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text for cell in row.cells))
    props = doc.core_properties
    metadata = {
        key: str(getattr(props, key))
        for key in ("title", "author", "subject", "keywords", "comments", "last_modified_by", "created", "modified")
        if getattr(props, key, None)
    }
    return ["\n".join(lines)], metadata


def _extract_xlsx(path: pathlib.Path) -> tuple[list[str], dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ExtractionError("openpyxl is required for XLSX extraction") from exc
    wb = load_workbook(path, read_only=True, data_only=True)
    pages: list[str] = []
    try:
        for ws in wb.worksheets:
            lines = [f"[sheet {ws.title}]"]
            for row in ws.iter_rows(values_only=True):
                values = ["" if value is None else str(value) for value in row]
                if any(values):
                    lines.append("\t".join(values))
            pages.append("\n".join(lines))
    finally:
        wb.close()
    props = wb.properties
    metadata = {
        key: str(getattr(props, key))
        for key in ("title", "creator", "subject", "description", "keywords", "created", "modified")
        if getattr(props, key, None)
    }
    return pages, metadata


def _extract_pptx(path: pathlib.Path) -> tuple[list[str], dict[str, Any]]:
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise ExtractionError("python-pptx is required for PPTX extraction") from exc
    prs = Presentation(path)
    pages: list[str] = []
    for index, slide in enumerate(prs.slides, start=1):
        lines = [f"[slide {index}]"]
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                text = shape.text_frame.text
                if text.strip():
                    lines.append(text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    lines.append(" | ".join(cell.text for cell in row.cells))
        pages.append("\n".join(lines))
    props = prs.core_properties
    metadata = {
        key: str(getattr(props, key))
        for key in ("title", "author", "subject", "keywords", "comments", "last_modified_by", "created", "modified")
        if getattr(props, key, None)
    }
    return pages, metadata


def _ocr_image(image: Any) -> str:
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as exc:
        raise ExtractionError("rapidocr_onnxruntime is required for OCR") from exc
    result, _ = RapidOCR()(image)
    if not result:
        return ""
    return "\n".join(str(item[1]) for item in result)


def _extract_image(path: pathlib.Path) -> tuple[list[str], dict[str, Any]]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise ExtractionError("Pillow is required for image extraction") from exc
    with Image.open(path) as image:
        return [_ocr_image(image)], {"width": image.width, "height": image.height, "mode": image.mode}


def extract_text(path: str | os.PathLike[str], *, ocr: bool = True) -> dict[str, Any]:
    file_path = pathlib.Path(path)
    if not file_path.is_file():
        raise ExtractionError(f"file not found: {file_path}")
    suffix = file_path.suffix.lower()
    warnings: list[str] = []
    metadata: dict[str, Any] = {}

    if suffix in PDF_SUFFIXES:
        pages, metadata = _safe_extract(_extract_pdf, file_path)
        method = "pymupdf"
        if ocr and sum(len(page.strip()) for page in pages) < 32:
            try:
                import pymupdf
                from PIL import Image
            except ImportError:
                warnings.append("OCR dependencies unavailable; using embedded PDF text only")
            else:
                ocr_pages: list[str] = []
                with pymupdf.open(file_path) as doc:
                    for page in doc:
                        pix = page.get_pixmap(dpi=180)
                        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                        ocr_pages.append(_ocr_image(image))
                if any(page.strip() for page in ocr_pages):
                    pages = ocr_pages
                    method = "pymupdf+rapidocr"
    elif suffix == ".docx":
        pages, metadata = _safe_extract(_extract_docx, file_path)
        method = "python-docx"
    elif suffix == ".xlsx":
        pages, metadata = _safe_extract(_extract_xlsx, file_path)
        method = "openpyxl"
    elif suffix == ".pptx":
        pages, metadata = _safe_extract(_extract_pptx, file_path)
        method = "python-pptx"
    elif suffix in IMAGE_SUFFIXES:
        if not ocr:
            raise ExtractionError("image extraction requires OCR")
        pages, metadata = _safe_extract(_extract_image, file_path)
        method = "rapidocr"
    elif suffix in TEXT_SUFFIXES:
        text = _safe_extract(_read_text, file_path)
        if suffix in {".json", ".jsonl"}:
            try:
                if suffix == ".json":
                    json.loads(text)
                else:
                    for line in text.splitlines():
                        if line.strip():
                            json.loads(line)
                method = "json"
            except json.JSONDecodeError:
                warnings.append("JSON validation failed; preserved raw text")
                method = "text"
        else:
            method = "text"
        pages = [text]
    else:
        raise ExtractionError(f"unsupported file type: {suffix or '(none)'}")

    normalized = [page.strip() for page in pages]
    return {
        "path": str(file_path),
        "suffix": suffix,
        "method": method,
        "pages": normalized,
        "page_count": len(normalized),
        "text": "\n\n".join(f"[page {i}]\n{text}" if len(normalized) > 1 else text for i, text in enumerate(normalized, 1)),
        "metadata": metadata,
        "warnings": warnings,
    }
