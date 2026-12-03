"""Explainable literature screening and ranking over a finite candidate snapshot."""

from __future__ import annotations

import json
import pathlib
import re
from typing import Any

from .contracts import build_result, validate_result
from .evidence import atomic_write_json
from .index import tokenize
from .report import render_report


def _records(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("candidates", "papers", "records", "items", "documents", "results"):
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        for value in data.values():
            if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
                return value
    return []


def _text(record: dict[str, Any]) -> str:
    fields = ("title", "abstract", "summary", "keywords", "keyword", "authors", "year", "doi")
    return "\n".join(str(record.get(field, "")) for field in fields if record.get(field) is not None)


def _normalize_doi(value: Any) -> str:
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", str(value or ""), flags=re.I).strip().lower()


def screen(case_dir: pathlib.Path, output_dir: pathlib.Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    case_path = case_dir / "case.json"
    data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.is_file() else {}
    records = _records(data)
    task_path = case_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8")[:4000] if task_path.is_file() else ""
    question = str(options.get("question") or data.get("question") or data.get("research_question") or task_text)
    include_terms = [str(item).lower() for item in options.get("include_terms", data.get("include_terms", []))]
    exclude_terms = [str(item).lower() for item in options.get("exclude_terms", data.get("exclude_terms", []))]
    min_year = options.get("min_year", data.get("min_year"))
    max_year = options.get("max_year", data.get("max_year"))
    top_k = int(options.get("top_k", data.get("top_k", 20)))

    query_terms = set(tokenize(question))
    seen_doi: dict[str, int] = {}
    seen_title: dict[str, int] = {}
    rows: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        text = _text(record)
        terms = set(tokenize(text))
        overlap = query_terms & terms
        score = float(len(overlap))
        title_terms = set(tokenize(str(record.get("title", ""))))
        score += 2.0 * len(query_terms & title_terms)
        reasons: list[str] = []
        if overlap:
            reasons.append("matched: " + ", ".join(sorted(overlap)[:12]))
        else:
            reasons.append("no direct query-term overlap")
        lowered = text.lower()
        excluded_by = [term for term in exclude_terms if term and term in lowered]
        included_by = [term for term in include_terms if term and term in lowered]
        if included_by:
            score += 3.0 * len(included_by)
            reasons.append("include terms: " + ", ".join(included_by))
        if excluded_by:
            score -= 5.0 * len(excluded_by)
            reasons.append("exclude terms: " + ", ".join(excluded_by))
        year_value = record.get("year")
        try:
            year = int(year_value) if year_value is not None else None
        except (TypeError, ValueError):
            year = None
        if min_year is not None and year is not None and year < int(min_year):
            score -= 4.0
            reasons.append(f"year {year} < min_year {min_year}")
        if max_year is not None and year is not None and year > int(max_year):
            score -= 4.0
            reasons.append(f"year {year} > max_year {max_year}")

        doi = _normalize_doi(record.get("doi"))
        title_key = re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", str(record.get("title", "")).lower())
        duplicate_of = None
        if doi and doi in seen_doi:
            duplicate_of = seen_doi[doi]
        elif title_key and title_key in seen_title:
            duplicate_of = seen_title[title_key]
        if duplicate_of is not None:
            duplicates.append({"index": index, "duplicate_of": duplicate_of, "doi": doi, "title": record.get("title", "")})
            reasons.append(f"duplicate/version of record {duplicate_of}")
            score -= 2.0
        else:
            if doi:
                seen_doi[doi] = index
            if title_key:
                seen_title[title_key] = index

        if excluded_by:
            label = "exclude"
        elif score >= 4.0 or included_by:
            label = "include"
        elif score >= 1.0:
            label = "maybe"
        else:
            label = "exclude"
        rows.append(
            {
                "record_index": index,
                "title": record.get("title", ""),
                "year": record.get("year", ""),
                "doi": record.get("doi", ""),
                "label": label,
                "score": round(score, 6),
                "reasons": reasons,
                "matched_terms": sorted(overlap),
                "duplicate_of": duplicate_of,
                "source": record,
            }
        )

    rows.sort(key=lambda row: ({"include": 0, "maybe": 1, "exclude": 2}[row["label"]], -row["score"], row["record_index"]))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    atomic_write_json(output_dir / "screening.json", {"question": question, "records": rows, "duplicates": duplicates})
    result = build_result(
        case_id=str(data.get("case_id", case_dir.name)),
        status="success" if records else "partial",
        outputs={"screening_path": "screening.json", "records": rows, "duplicates": duplicates, "top_k": rows[:top_k]},
        evidence=[
            {"path": "case.json", "quote": json.dumps(row["source"], ensure_ascii=False)[:1200], "record_index": row["record_index"]}
            for row in rows
        ],
        uncertainty=[] if records else ["no candidate records found in case.json"],
        metrics={
            "candidates": len(records),
            "included": sum(row["label"] == "include" for row in rows),
            "maybe": sum(row["label"] == "maybe" for row in rows),
            "excluded": sum(row["label"] == "exclude" for row in rows),
            "duplicates": len(duplicates),
        },
    )
    validate_result(result, required_outputs=("screening_path", "records", "duplicates", "top_k"))
    atomic_write_json(output_dir / "result.json", result)
    (output_dir / "report.html").write_text(render_report(result), encoding="utf-8")
    return result
