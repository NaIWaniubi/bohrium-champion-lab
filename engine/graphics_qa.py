"""Scientific graphics QA for images, SVGs, PDFs, and figure series."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import xml.etree.ElementTree as ET
from typing import Any

from .evidence import atomic_write_json


def _inspect_image(path: pathlib.Path) -> dict[str, Any]:
    from PIL import Image
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        return {
            "kind": "image",
            "format": image.format,
            "width": image.width,
            "height": image.height,
            "mode": image.mode,
            "has_alpha": "A" in image.getbands() or "transparency" in image.info,
            "dpi": list(image.info.get("dpi", ())) if image.info.get("dpi") else None,
            "bytes": path.stat().st_size,
        }


def _inspect_pdf(path: pathlib.Path) -> dict[str, Any]:
    import pymupdf
    with pymupdf.open(path) as doc:
        pages = []
        for page in doc:
            pages.append({"width": round(page.rect.width, 3), "height": round(page.rect.height, 3), "text_chars": len(page.get_text("text").strip()), "images": len(page.get_images(full=True))})
        return {"kind": "pdf", "width": round(pages[0]["width"], 3) if len(pages) == 1 else None, "height": round(pages[0]["height"], 3) if len(pages) == 1 else None, "pages": pages, "page_count": len(pages), "bytes": path.stat().st_size}


def _inspect_svg(path: pathlib.Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    root = ET.fromstring(text)
    width = root.attrib.get("width")
    height = root.attrib.get("height")
    viewbox = root.attrib.get("viewBox")
    external = []
    for element in root.iter():
        for key, value in element.attrib.items():
            if key.endswith("href") and re.match(r"https?://", value):
                external.append(value)
    colors = sorted(set(re.findall(r"#[0-9A-Fa-f]{3,8}\b", text)))
    fonts = sorted(set(re.findall(r"font-family\s*=\s*['\"]([^'\"]+)", text)))
    def _dimension(value: str | None) -> float | None:
        if not value:
            return None
        match = re.match(r"([0-9.]+)", value)
        return float(match.group(1)) if match else None

    return {"kind": "svg", "width": _dimension(width), "height": _dimension(height), "width_raw": width, "height_raw": height, "viewBox": viewbox, "external_resources": external, "colors": colors, "fonts": fonts, "text_elements": len(root.findall(".//{http://www.w3.org/2000/svg}text")), "bytes": path.stat().st_size}


def inspect_graphics(paths: list[pathlib.Path], *, require_same_size: bool = False) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    items: list[dict[str, Any]] = []
    for path in paths:
        if not path.is_file():
            errors.append(f"missing file: {path}")
            continue
        if path.stat().st_size == 0:
            errors.append(f"empty file: {path}")
            continue
        try:
            suffix = path.suffix.lower()
            if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
                info = _inspect_image(path)
            elif suffix == ".pdf":
                info = _inspect_pdf(path)
            elif suffix == ".svg":
                info = _inspect_svg(path)
            else:
                errors.append(f"unsupported graphics format: {path}")
                continue
            info["path"] = str(path)
            items.append(info)
            if info["kind"] == "svg" and info["external_resources"]:
                warnings.append(f"SVG has external resources: {path}")
        except Exception as exc:
            errors.append(f"cannot inspect {path}: {type(exc).__name__}: {exc}")
    if require_same_size and len(items) > 1:
        sizes = {(item.get("width"), item.get("height")) for item in items}
        if len(sizes) > 1:
            errors.append(f"series size mismatch: {sorted(sizes, key=str)}")
        styles = {(tuple(item.get("colors", [])), tuple(item.get("fonts", []))) for item in items if item["kind"] == "svg"}
        if len(styles) > 1:
            warnings.append("series style signatures differ")
    return {"ok": not errors, "files": items, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--same-size", action="store_true")
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    report = inspect_graphics([pathlib.Path(item) for item in args.paths], require_same_size=args.same_size)
    if args.output:
        atomic_write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
