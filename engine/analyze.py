"""Dependency-light tabular data profiling and reproducible analysis."""

from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import statistics
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .report import render_report


def _number(value: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def profile_csv(path: pathlib.Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(8192)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(handle, dialect=dialect)
        rows = list(reader)
        columns = list(reader.fieldnames or [])
    profiles: list[dict[str, Any]] = []
    for column in columns:
        values = [row.get(column, "") for row in rows]
        present = [value for value in values if value is not None and str(value).strip() != ""]
        numeric = [_number(value) for value in present]
        numeric_present = [value for value in numeric if value is not None]
        is_numeric = bool(numeric_present) and len(numeric_present) >= max(1, int(0.8 * len(present)))
        item: dict[str, Any] = {
            "name": column,
            "dtype": "numeric" if is_numeric else "text",
            "missing": len(values) - len(present),
            "unique": len(set(present)),
        }
        if is_numeric and numeric_present:
            item.update(
                {
                    "min": min(numeric_present),
                    "max": max(numeric_present),
                    "mean": statistics.fmean(numeric_present),
                    "median": statistics.median(numeric_present),
                    "stdev": statistics.stdev(numeric_present) if len(numeric_present) > 1 else 0.0,
                }
            )
        else:
            item["examples"] = list(dict.fromkeys(present))[:5]
        profiles.append(item)
    return {"path": path.name, "rows": len(rows), "columns": columns, "profiles": profiles}


def _svg_bar_chart(profiles: list[dict[str, Any]]) -> str:
    numeric = [item for item in profiles if item["dtype"] == "numeric" and "mean" in item][:12]
    if not numeric:
        return "<svg xmlns='http://www.w3.org/2000/svg' width='800' height='120'><text x='20' y='60'>No numeric columns</text></svg>"
    max_abs = max(abs(float(item["mean"])) for item in numeric) or 1.0
    parts = ["<svg xmlns='http://www.w3.org/2000/svg' width='800' height='%d'>" % (80 + 42 * len(numeric))]
    for index, item in enumerate(numeric):
        y = 40 + index * 42
        width = abs(float(item["mean"])) / max_abs * 520
        parts.append(f"<text x='10' y='{y+18}' font-size='14'>{item['name']}</text>")
        parts.append(f"<rect x='180' y='{y}' width='{width:.2f}' height='24' fill='#2563eb'/>")
        parts.append(f"<text x='{190+width:.2f}' y='{y+18}' font-size='14'>{item['mean']:.4g}</text>")
    parts.append("</svg>")
    return "".join(parts)


def analyze(input_dir: pathlib.Path, output_dir: pathlib.Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    tables: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in sorted(input_dir.rglob("*.csv")):
        try:
            tables.append(profile_csv(path))
        except Exception as exc:  # noqa: BLE001 - preserve partial analysis
            warnings.append(f"{path.name}: {type(exc).__name__}: {exc}")
    for path in sorted(input_dir.rglob("*.xlsx")):
        try:
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True, data_only=True)
            for ws in wb.worksheets:
                rows = list(ws.iter_rows(values_only=True))
                if not rows:
                    continue
                columns = [str(value) for value in rows[0]]
                table_rows = [dict(zip(columns, row)) for row in rows[1:]]
                profiles = []
                for column in columns:
                    values = [row.get(column) for row in table_rows]
                    present = [value for value in values if value is not None and str(value).strip() != ""]
                    numeric = [_number(str(value)) for value in present]
                    numeric_present = [value for value in numeric if value is not None]
                    is_numeric = bool(numeric_present) and len(numeric_present) >= max(1, int(0.8 * len(present)))
                    item = {"name": column, "dtype": "numeric" if is_numeric else "text", "missing": len(values) - len(present), "unique": len(set(map(str, present)))}
                    if is_numeric and numeric_present:
                        item.update({"min": min(numeric_present), "max": max(numeric_present), "mean": statistics.fmean(numeric_present), "median": statistics.median(numeric_present), "stdev": statistics.stdev(numeric_present) if len(numeric_present) > 1 else 0.0})
                    else:
                        item["examples"] = list(dict.fromkeys(map(str, present)))[:5]
                    profiles.append(item)
                tables.append({"path": f"{path.name}#{ws.title}", "rows": len(table_rows), "columns": columns, "profiles": profiles})
            wb.close()
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{path.name}: {type(exc).__name__}: {exc}")

    atomic_write_json(output_dir / "analysis.json", {"tables": tables, "warnings": warnings})
    lines = ["# Data Analysis Report", ""]
    for table in tables:
        lines += [f"## {table['path']}", "", f"Rows: {table['rows']}", "", "| Column | Type | Missing | Unique | Min | Max | Mean | Median |", "|---|---|---:|---:|---:|---:|---:|---:|"]
        for item in table["profiles"]:
            lines.append(f"| {item['name']} | {item['dtype']} | {item['missing']} | {item['unique']} | {item.get('min','')} | {item.get('max','')} | {item.get('mean','')} | {item.get('median','')} |")
        lines.append("")
    if warnings:
        lines += ["## Warnings", ""] + [f"- {warning}" for warning in warnings]
    (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    numeric_profiles = [item for table in tables for item in table["profiles"]]
    (output_dir / "means.svg").write_text(_svg_bar_chart(numeric_profiles), encoding="utf-8")
    result = build_result(
        case_id=input_dir.name,
        status="success" if tables and not warnings else "partial",
        outputs={"analysis_path": "analysis.json", "report_path": "report.md", "chart_path": "means.svg", "tables": tables},
        evidence=[{"path": table["path"], "quote": f"rows={table['rows']}, columns={len(table['columns'])}"} for table in tables],
        uncertainty=warnings,
        metrics={"tables": len(tables), "rows": sum(table["rows"] for table in tables), "warnings": len(warnings)},
    )
    validate_result(result, required_outputs=("analysis_path", "report_path", "chart_path", "tables"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = analyze(pathlib.Path(args.input_dir), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
