from engine.benchmark import QueryCase, compare_baseline, evaluate_index
from engine.index import BM25Index, Chunk


def _index():
    chunks = [
        Chunk("1", "papers/quantum.pdf", 1, "", "quantum retrieval benchmark", "a", 0, 10),
        Chunk("2", "papers/cooking.pdf", 1, "", "cooking recipe", "b", 0, 10),
        Chunk("3", "notes/quantum.txt", None, "", "quantum notes", "c", 0, 10),
    ]
    return BM25Index(chunks)


def test_evaluate_index_metrics():
    cases = [QueryCase("q1", "quantum", frozenset({"papers/quantum.pdf", "notes/quantum.txt"}))]
    result = evaluate_index(_index(), cases, k=2)
    assert result["summary"]["precision_at_k"] == 1.0
    assert result["summary"]["recall_at_k"] == 1.0
    assert result["summary"]["mrr"] == 1.0


def test_compare_baseline_shows_delta():
    cases = [QueryCase("q1", "quantum", frozenset({"papers/quantum.pdf"}))]
    result = compare_baseline(
        _index(),
        cases,
        ["papers/quantum.pdf", "papers/cooking.pdf", "notes/quantum.txt"],
        k=2,
    )
    assert result["skill"]["summary"]["precision_at_k"] >= result["baseline"]["summary"]["precision_at_k"]
    assert "delta" in result
