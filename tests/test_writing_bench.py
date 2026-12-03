import json
import pathlib

from engine.writing_bench import run_suite


def test_writing_bench_skill_beats_naive_baseline(tmp_path: pathlib.Path):
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"cases": [
        {"id": "d1", "kind": "defensive", "text": "It is important to note that x is very important. The method is defined as a very conservative protocol.", "expected_remove": ["It is important to note that", "very"], "expected_keep": ["very conservative"]},
        {"id": "s1", "kind": "scope", "candidates": [{"id": "E1", "text": "This is very important.", "context": "Results", "expected": "edit"}, {"id": "E2", "text": "This is defined as a very conservative protocol.", "context": "Methods", "expected": "keep"}]},
        {"id": "t1", "kind": "terminology", "text": "Machine Learning (机器学习) is used.", "expected": [{"en": "Machine Learning", "zh": "机器学习"}]}
    ]}), encoding="utf-8")
    report = run_suite(cases)
    rows = {row["case_id"]: row for row in report["cases"]}
    assert rows["d1"]["skill"]["protected_keep_rate"] > rows["d1"]["baseline"]["protected_keep_rate"]
    assert rows["s1"]["skill"]["accuracy"] > rows["s1"]["baseline"]["accuracy"]
    assert rows["t1"]["skill"]["precision"] > rows["t1"]["baseline"]["precision"]
