import json
import pathlib

from engine.contracts import build_result
from engine.qa_gate import run_qa


def test_qa_gate_pass_and_fail(tmp_path: pathlib.Path):
    result = build_result(
        "case-1",
        "success",
        outputs={"innovation_evidence": ["new capability"]},
        evidence=[{"path": "source.txt", "quote": "evidence"}],
    )
    result_path = tmp_path / "result.json"
    result_path.write_text(json.dumps(result), encoding="utf-8")
    benchmark = tmp_path / "benchmark.json"
    benchmark.write_text(json.dumps({"delta": {"precision_at_k": 0.2, "recall_at_k": 0.1, "mrr": 0.1}}), encoding="utf-8")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "SKILL.md").write_text("---\nname: demo\ndescription: demo\n---\n", encoding="utf-8")
    (bundle / "GITHUB_URL.txt").write_text("https://github.com/example/demo\n", encoding="utf-8")
    report = run_qa(result_path, bundle, benchmark)
    assert report["ok"] is True

    result["status"] = "success"
    result["uncertainty"] = ["unresolved"]
    result_path.write_text(json.dumps(result), encoding="utf-8")
    report = run_qa(result_path, bundle, benchmark)
    assert report["ok"] is False
