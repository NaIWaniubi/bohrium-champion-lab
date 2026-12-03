import pathlib

from engine.dual_review import MockReviewer, dual_review


def test_dual_review_agreement(tmp_path: pathlib.Path):
    configs = [
        {"id": "a", "mock_review": {"score": 80, "issues": [], "evidence": [], "uncertainties": []}},
        {"id": "b", "mock_review": {"score": 82, "issues": [], "evidence": [], "uncertainties": []}},
    ]
    runner = MockReviewer({item["id"]: item["mock_review"] for item in configs})
    report = dual_review("candidate", {"dimensions": []}, configs, runner, cwd=tmp_path)
    assert report["valid_reviews"] == 2
    assert report["score_agreement"] is True
    assert report["needs_second_review"] is False
