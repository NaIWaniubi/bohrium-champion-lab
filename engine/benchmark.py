"""Reproducible retrieval benchmarks and baseline comparisons."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable

from .index import BM25Index, SearchHit, tokenize


@dataclass(frozen=True)
class QueryCase:
    case_id: str
    query: str
    relevant_paths: frozenset[str]


def _hit_path(hit: SearchHit) -> str:
    return hit.chunk.path


def precision_at_k(hits: Iterable[SearchHit], relevant: set[str], k: int) -> float:
    rows = list(hits)[:k]
    if not rows:
        return 0.0
    return sum(1 for hit in rows if _hit_path(hit) in relevant) / len(rows)


def recall_at_k(hits: Iterable[SearchHit], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    rows = list(hits)[:k]
    return len({_hit_path(hit) for hit in rows if _hit_path(hit) in relevant}) / len(relevant)


def reciprocal_rank(hits: Iterable[SearchHit], relevant: set[str]) -> float:
    for rank, hit in enumerate(hits, start=1):
        if _hit_path(hit) in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(hits: Iterable[SearchHit], relevant: set[str], k: int) -> float:
    rows = list(hits)[:k]
    dcg = sum(1.0 / math.log2(rank + 1) for rank, hit in enumerate(rows, start=1) if _hit_path(hit) in relevant)
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def evaluate_index(index: BM25Index, cases: Iterable[QueryCase], *, k: int = 5) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for case in cases:
        hits = index.search(case.query, limit=k)
        relevant = set(case.relevant_paths)
        rows.append(
            {
                "case_id": case.case_id,
                "precision_at_k": precision_at_k(hits, relevant, k),
                "recall_at_k": recall_at_k(hits, relevant, k),
                "reciprocal_rank": reciprocal_rank(hits, relevant),
                "ndcg_at_k": ndcg_at_k(hits, relevant, k),
                "hit_paths": [_hit_path(hit) for hit in hits],
            }
        )
    count = len(rows) or 1
    return {
        "k": k,
        "cases": rows,
        "summary": {
            "precision_at_k": sum(row["precision_at_k"] for row in rows) / count,
            "recall_at_k": sum(row["recall_at_k"] for row in rows) / count,
            "mrr": sum(row["reciprocal_rank"] for row in rows) / count,
            "ndcg_at_k": sum(row["ndcg_at_k"] for row in rows) / count,
        },
    }


def filename_baseline(paths: Iterable[str], query: str, *, k: int = 5) -> list[dict[str, Any]]:
    terms = set(tokenize(query))
    scored: list[dict[str, Any]] = []
    for path in paths:
        name = path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        tokens = set(tokenize(name))
        overlap = len(terms & tokens)
        scored.append({"path": path, "score": float(overlap), "matched_terms": sorted(terms & tokens)})
    return sorted(scored, key=lambda row: (-row["score"], row["path"]))[:k]


def compare_baseline(index: BM25Index, cases: Iterable[QueryCase], paths: Iterable[str], *, k: int = 5) -> dict[str, Any]:
    case_list = list(cases)
    skill = evaluate_index(index, case_list, k=k)
    path_list = list(paths)
    baseline_rows: list[dict[str, Any]] = []
    for case in case_list:
        hits = filename_baseline(path_list, case.query, k=k)
        relevant = set(case.relevant_paths)
        hit_paths = [hit["path"] for hit in hits]
        p = sum(1 for path in hit_paths if path in relevant) / len(hit_paths) if hit_paths else 0.0
        r = len({path for path in hit_paths if path in relevant}) / len(relevant) if relevant else 0.0
        rr = next((1.0 / rank for rank, path in enumerate(hit_paths, start=1) if path in relevant), 0.0)
        baseline_rows.append({"case_id": case.case_id, "precision_at_k": p, "recall_at_k": r, "reciprocal_rank": rr, "hit_paths": hit_paths})
    count = len(baseline_rows) or 1
    baseline = {
        "k": k,
        "cases": baseline_rows,
        "summary": {
            "precision_at_k": sum(row["precision_at_k"] for row in baseline_rows) / count,
            "recall_at_k": sum(row["recall_at_k"] for row in baseline_rows) / count,
            "mrr": sum(row["reciprocal_rank"] for row in baseline_rows) / count,
        },
    }
    return {
        "skill": skill,
        "baseline": baseline,
        "delta": {
            key: skill["summary"][key] - baseline["summary"][key]
            for key in ("precision_at_k", "recall_at_k", "mrr")
        },
    }
