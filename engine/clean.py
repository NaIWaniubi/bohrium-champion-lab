"""Reproducible tabular cleaning with explicit rules and quality evidence."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import pathlib
import re
import statistics
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json, sha256_file
from .report import render_report

_MISSING = {"", "-", "--", "na", "n/a", "nan", "null", "none", "-999", "-999.0"}


def _norm_column(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "_", str(name).strip()).strip("_").lower()
    return text or "column"


def _parse(value: Any) -> Any:
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in _MISSING:
        return None
    try:
        number = float(text)
        if number != number or number in {float("inf"), float("-inf")}:
            return None
        return int(number) if number.is_integer() else number
    except ValueError:
        return text


def clean_csv(path: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    before_hash = sha256_file(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        original_columns = list(reader.fieldnames or [])
    columns = [_norm_column(name) for name in original_columns]
    normalized: list[dict[str, Any]] = []
    missing_counts = {column: 0 for column in columns}
    for row in rows:
        item: dict[str, Any] = {}
        for original, column in zip(original_columns, columns):
            value = _parse(row.get(original))
            if value is None:
                missing_counts[column] += 1
            item[column] = value
        normalized.append(item)

    seen: set[tuple[Any, ...]] = set()
    deduped: list[dict[str, Any]] = []
    duplicates = 0
    for row in normalized:
        key = tuple(row.get(column) for column in columns)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        deduped.append(row)

    outliers: list[dict[str, Any]] = []
    if options.get("outlier_method", "iqr") == "iqr":
        for column in columns:
            values = [row[column] for row in deduped if isinstance(row[column], (int, float))]
            if len(values) < 4:
                continue
            q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
            iqr = q3 - q1
            if iqr <= 0:
                continue
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            for index, row in enumerate(deduped):
                value = row.get(column)
                if isinstance(value, (int, float)) and (value < low or value > high):
                    outliers.append({"row": index, "column": column, "value": value, "low": low, "high": high, "action": "flagged_not_removed"})

    cleaned_path = output_dir / "cleaned.csv"
    with cleaned_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(deduped)

    report = {
        "source": path.name,
        "source_sha256": before_hash,
        "rows_before": len(rows),
        "rows_after": len(deduped),
        "duplicates_removed": duplicates,
        "columns": columns,
        "missing_counts": missing_counts,
        "outliers": outliers,
        "rules": {"missing_tokens": sorted(_MISSING), "dedup": "exact normalized row", "outlier_method": "IQR 1.5, flag only"},
    }
    atomic_write_json(output_dir / "quality_report.json", report)
    result = build_result(
        case_id=path.stem,
        status="success",
        outputs={"cleaned_path": "cleaned.csv", "quality_report_path": "quality_report.json", "rows": deduped, "report": report},
        evidence=[{"path": path.name, "sha256": before_hash, "quote": f"rows={len(rows)}, columns={len(columns)}"}],
        uncertainty=[f"outlier flagged: row {item['row']} column {item['column']} value {item['value']}" for item in outliers],
        changes=[{"operation": "normalize_columns", "before": original_columns, "after": columns}, {"operation": "remove_exact_duplicates", "count": duplicates}],
        metrics={"rows_before": len(rows), "rows_after": len(deduped), "duplicates_removed": duplicates, "missing_cells": sum(missing_counts.values()), "outliers_flagged": len(outliers)},
    )
    validate_result(result, required_outputs=("cleaned_path", "quality_report_path", "rows", "report"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = clean_csv(pathlib.Path(args.input), pathlib.Path(args.output_dir))
    print(json.dumps({"case_id": result["case_id"], "status": result["status"], "metrics": result["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
