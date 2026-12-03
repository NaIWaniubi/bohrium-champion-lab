"""Source-mapped scientific charts with SVG and PNG exports."""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import pathlib
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json, sha256_file
from .report import render_report


def _read_csv(path: pathlib.Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _svg_chart(title: str, x_label: str, y_label: str, points: list[dict[str, Any]], kind: str) -> str:
    width, height = 960, 640
    left, right, top, bottom = 90, 40, 80, 90
    plot_w, plot_h = width - left - right, height - top - bottom
    xs = [float(point["x"]) for point in points]
    ys = [float(point["y"]) for point in points]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if xmin == xmax:
        xmin, xmax = xmin - 1, xmax + 1
    if ymin == ymax:
        ymin, ymax = ymin - 1, ymax + 1
    def sx(x: float) -> float:
        return left + (x - xmin) / (xmax - xmin) * plot_w
    def sy(y: float) -> float:
        return top + plot_h - (y - ymin) / (ymax - ymin) * plot_h
    parts = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>"]
    parts.append("<rect width='100%' height='100%' fill='white'/>")
    parts.append(f"<text x='{width/2}' y='38' text-anchor='middle' font-size='24' font-family='sans-serif'>{html.escape(title)}</text>")
    parts.append(f"<line x1='{left}' y1='{top}' x2='{left}' y2='{top+plot_h}' stroke='#111' stroke-width='2'/>")
    parts.append(f"<line x1='{left}' y1='{top+plot_h}' x2='{left+plot_w}' y2='{top+plot_h}' stroke='#111' stroke-width='2'/>")
    for i in range(6):
        y = top + plot_h * i / 5
        value = ymax - (ymax - ymin) * i / 5
        parts.append(f"<line x1='{left}' y1='{y:.2f}' x2='{left+plot_w}' y2='{y:.2f}' stroke='#e5e7eb'/>")
        parts.append(f"<text x='{left-10}' y='{y+5:.2f}' text-anchor='end' font-size='13'>{value:.3g}</text>")
    for i in range(6):
        x = left + plot_w * i / 5
        value = xmin + (xmax - xmin) * i / 5
        parts.append(f"<text x='{x:.2f}' y='{top+plot_h+25}' text-anchor='middle' font-size='13'>{value:.3g}</text>")
    parts.append(f"<text x='{left+plot_w/2}' y='{height-25}' text-anchor='middle' font-size='17'>{html.escape(x_label)}</text>")
    parts.append(f"<text x='25' y='{top+plot_h/2}' text-anchor='middle' transform='rotate(-90 25 {top+plot_h/2})' font-size='17'>{html.escape(y_label)}</text>")
    if kind == "line":
        coords = " ".join(f"{sx(float(p['x'])):.2f},{sy(float(p['y'])):.2f}" for p in points)
        parts.append(f"<polyline points='{coords}' fill='none' stroke='#2563eb' stroke-width='3'/>")
    for point in points:
        x, y = sx(float(point["x"])), sy(float(point["y"]))
        if kind == "bar":
            parts.append(f"<rect x='{x-plot_w/max(1,len(points))*0.35:.2f}' y='{y:.2f}' width='{plot_w/max(1,len(points))*0.7:.2f}' height='{top+plot_h-y:.2f}' fill='#2563eb'/>")
        else:
            parts.append(f"<circle cx='{x:.2f}' cy='{y:.2f}' r='5' fill='#dc2626'/>")
    parts.append(f"<text x='{left}' y='{height-5}' font-size='12' fill='#555'>Source rows: {len(points)}; values mapped directly from input table.</text>")
    parts.append("</svg>")
    return "".join(parts)


def generate_chart(csv_path: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    columns, rows = _read_csv(csv_path)
    x_col = str(options.get("x_column") or columns[0])
    y_col = str(options.get("y_column") or columns[1])
    kind = str(options.get("kind", "scatter"))
    if kind not in {"scatter", "line", "bar"}:
        raise ValueError("kind must be scatter, line, or bar")
    points: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        try:
            y_value = float(row[y_col])
            try:
                x_value = float(row[x_col])
                x_raw = row[x_col]
            except (KeyError, TypeError, ValueError):
                x_value = float(index)
                x_raw = row.get(x_col, "")
            points.append({"row": index, "x": x_value, "x_raw": x_raw, "y": y_value})
        except (KeyError, TypeError, ValueError):
            skipped.append({"row": index, "reason": "non_numeric_or_missing"})
    if not points:
        raise ValueError("no numeric points available")
    title = str(options.get("title") or f"{y_col} vs {x_col}")
    svg = _svg_chart(title, x_col, y_col, points, kind)
    (output_dir / "chart.svg").write_text(svg, encoding="utf-8")
    try:
        import cairosvg
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(output_dir / "chart.png"))
        png_ok = True
    except Exception:
        png_ok = False
    chart_data = {"title": title, "kind": kind, "x_column": x_col, "y_column": y_col, "points": points, "skipped": skipped, "source_sha256": sha256_file(csv_path)}
    atomic_write_json(output_dir / "chart_data.json", chart_data)
    result = build_result(
        case_id=csv_path.stem,
        status="success" if png_ok and not skipped else "partial",
        outputs={"svg_path": "chart.svg", "png_path": "chart.png" if png_ok else "", "data_path": "chart_data.json", "chart": chart_data},
        evidence=[{"path": csv_path.name, "sha256": chart_data["source_sha256"], "quote": json.dumps(point, ensure_ascii=False)} for point in points],
        uncertainty=([f"row {item['row']} skipped: {item['reason']}" for item in skipped] + ([] if png_ok else ["PNG rendering unavailable"])),
        metrics={"points": len(points), "skipped": len(skipped), "png_rendered": png_ok},
    )
    validate_result(result, required_outputs=("svg_path", "data_path", "chart"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--kind", choices=["scatter", "line", "bar"], default="scatter")
    args = parser.parse_args()
    result = generate_chart(pathlib.Path(args.input), pathlib.Path(args.output_dir), {"kind": args.kind})
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
