import json
import pathlib

from engine.ab_harness import MockRunner, run_ab


def test_run_ab_mock_shows_skill_gain(tmp_path: pathlib.Path):
    cases = [
        {
            "id": "d1",
            "kind": "defensive",
            "prompt": "rewrite",
            "text": "It is important to note that x is very important. The method is defined as a very conservative protocol.",
            "expected_remove": ["It is important to note that", "very"],
            "expected_keep": ["very conservative"],
            "mock_outputs": {
                "baseline": json.dumps({"result": {"rewritten": "x is important. The method is defined as a conservative protocol."}}),
                "skill": json.dumps({"result": {"rewritten": "x is very important. The method is defined as a very conservative protocol."}}),
            },
        }
    ]
    report = run_ab(cases, MockRunner({case["id"]: case["mock_outputs"] for case in cases}), repetitions=2)
    assert report["summary"]["skill"]["defensive"]["protected_keep_rate"] > report["summary"]["baseline"]["defensive"]["protected_keep_rate"]
    assert len(report["rows"]) == 4
