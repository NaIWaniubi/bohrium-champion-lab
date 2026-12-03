import json
import pathlib

from engine.review import review_document
from engine.screening import screen
from engine.search_skill import run as run_search
from engine.translation import process_translation


def test_search_skips_corrupt_file_and_returns_partial(tmp_path: pathlib.Path):
    src = tmp_path / "corpus"
    src.mkdir()
    (src / "good.txt").write_text("quantum evidence", encoding="utf-8")
    (src / "bad.pdf").write_bytes(b"not a pdf")
    result = run_search(src, tmp_path / "out")
    assert result["status"] == "partial"
    assert any("bad.pdf" in item for item in result["uncertainty"])


def test_screening_empty_candidates_is_partial(tmp_path: pathlib.Path):
    case = tmp_path / "case"
    case.mkdir()
    (case / "case.json").write_text(json.dumps({"case_id": "empty", "question": "x", "candidates": []}), encoding="utf-8")
    result = screen(case, tmp_path / "out")
    assert result["status"] == "partial"
    assert result["metrics"]["candidates"] == 0


def test_translation_missing_span_is_partial(tmp_path: pathlib.Path):
    source = tmp_path / "source.txt"
    source.write_text("Accuracy improved by 50% [1].", encoding="utf-8")
    translation = tmp_path / "translation.md"
    translation.write_text("准确率提升了。", encoding="utf-8")
    result = process_translation(source, translation, tmp_path / "out")
    assert result["status"] == "partial"
    assert result["metrics"]["missing_spans"] >= 1


def test_review_unreadable_file_is_failed(tmp_path: pathlib.Path):
    source = tmp_path / "bad.pdf"
    source.write_bytes(b"not a pdf")
    result = review_document(source, tmp_path / "out")
    assert result["status"] == "failed"
