"""Chunking and zero-dependency BM25 retrieval with CJK-aware tokenization."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

_LATIN = re.compile(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*")
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _LATIN.finditer(text.lower()):
        tokens.append(match.group(0))
    for match in _CJK_RUN.finditer(text):
        run = match.group(0)
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def chunk_text(text: str, *, max_chars: int = 900, overlap: int = 120) -> list[str]:
    if max_chars <= overlap or overlap < 0:
        raise ValueError("require 0 <= overlap < max_chars")
    text = text.strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            for start in range(0, len(paragraph), max_chars - overlap):
                piece = paragraph[start : start + max_chars]
                if piece.strip():
                    chunks.append(piece.strip())
                if start + max_chars >= len(paragraph):
                    break
            continue
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            current = paragraph
    if current:
        chunks.append(current)
    return chunks


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    path: str
    page: int | None
    section: str
    text: str
    sha256: str
    start_char: int
    end_char: int


@dataclass(frozen=True)
class SearchHit:
    chunk: Chunk
    score: float
    matched_terms: tuple[str, ...]


def build_chunks(documents: Iterable[dict[str, Any]], *, max_chars: int = 900, overlap: int = 120) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc in documents:
        path = str(doc.get("path", ""))
        pages = doc.get("pages") or [doc.get("text", "")]
        for page_index, page_text in enumerate(pages, start=1):
            page = page_index if len(pages) > 1 or doc.get("page_count", 1) > 1 else None
            for piece in chunk_text(str(page_text), max_chars=max_chars, overlap=overlap):
                digest = hashlib.sha256(piece.encode("utf-8")).hexdigest()
                chunk_id = f"{path}:{page or 0}:{digest[:16]}"
                chunks.append(
                    Chunk(
                        chunk_id=chunk_id,
                        path=path,
                        page=page,
                        section=str(doc.get("metadata", {}).get("title", "")),
                        text=piece,
                        sha256=digest,
                        start_char=0,
                        end_char=len(piece),
                    )
                )
    return chunks


class BM25Index:
    def __init__(self, chunks: Iterable[Chunk], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = list(chunks)
        self.k1 = k1
        self.b = b
        self.doc_tokens = [tokenize(chunk.text) for chunk in self.chunks]
        self.doc_len = [len(tokens) for tokens in self.doc_tokens]
        self.avgdl = sum(self.doc_len) / len(self.doc_len) if self.doc_len else 0.0
        self.df: Counter[str] = Counter()
        self.tf: list[Counter[str]] = []
        for tokens in self.doc_tokens:
            counts = Counter(tokens)
            self.tf.append(counts)
            self.df.update(counts.keys())
        self.n = len(self.chunks)

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def search(self, query: str, *, limit: int = 10, min_score: float = 0.0) -> list[SearchHit]:
        terms = list(dict.fromkeys(tokenize(query)))
        if not terms or not self.chunks:
            return []
        scores: list[float] = []
        matches: list[set[str]] = []
        for tokens, counts in zip(self.doc_tokens, self.tf):
            dl = len(tokens)
            score = 0.0
            hit_terms: set[str] = set()
            for term in terms:
                tf = counts.get(term, 0)
                if not tf:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
                score += self.idf(term) * (tf * (self.k1 + 1) / denom)
                hit_terms.add(term)
            scores.append(score)
            matches.append(hit_terms)
        order = sorted(range(self.n), key=lambda i: (-scores[i], self.chunks[i].chunk_id))
        return [
            SearchHit(self.chunks[i], scores[i], tuple(sorted(matches[i])))
            for i in order
            if scores[i] > min_score
        ][:limit]


def reciprocal_rank_fusion(rankings: Iterable[Iterable[SearchHit]], *, k: int = 60) -> dict[str, float]:
    scores: defaultdict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.chunk.chunk_id] += 1.0 / (k + rank)
    return dict(scores)
