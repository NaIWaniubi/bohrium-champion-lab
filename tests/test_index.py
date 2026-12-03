from engine.index import BM25Index, Chunk, build_chunks, chunk_text, reciprocal_rank_fusion, tokenize


def _chunk(text: str, idx: int = 0) -> Chunk:
    return Chunk(f"c{idx}", f"f{idx}.txt", None, "", text, "sha", 0, len(text))


def test_tokenize_cjk_and_latin():
    tokens = tokenize("玻尔 AI 产品挑战赛")
    assert "ai" in tokens
    assert "玻尔" in tokens
    assert "尔 " not in tokens


def test_chunk_text_bounds_and_overlap():
    text = "a" * 250
    chunks = chunk_text(text, max_chars=100, overlap=20)
    assert len(chunks) >= 3
    assert all(len(chunk) <= 100 for chunk in chunks)


def test_bm25_ranks_relevant_chunk():
    chunks = [
        _chunk("quantum retrieval evidence and source tracing", 0),
        _chunk("unrelated cooking recipe with tomatoes", 1),
        _chunk("quantum retrieval benchmark", 2),
    ]
    index = BM25Index(chunks)
    hits = index.search("quantum retrieval", limit=3)
    assert hits
    assert hits[0].score >= hits[1].score
    assert "quantum" in hits[0].matched_terms or "retrieval" in hits[0].matched_terms


def test_build_chunks_and_rrf():
    docs = [{"path": "paper.pdf", "pages": ["first page", "second page"], "page_count": 2}]
    chunks = build_chunks(docs, max_chars=100, overlap=10)
    assert len(chunks) == 2
    assert chunks[1].page == 2
    index = BM25Index(chunks)
    first = index.search("first", limit=2)
    second = index.search("second", limit=2)
    fused = reciprocal_rank_fusion([first, second])
    assert set(fused) == {chunk.chunk_id for chunk in chunks}
