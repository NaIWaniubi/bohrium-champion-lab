"""Official-like A/B harness with deterministic evaluation and dual review."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable

from .defensive import analyze as analyze_defensive
from .scope_classifier import classify_candidate
from .terminology import extract_terms
from .writing_quality import analyze_rewrite

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_ZCODE = pathlib.Path(r"F:\ZCode\resources\glm\zcode.cjs")
DEFAULT_PROVIDER_CONFIG = pathlib.Path(r"E:\myzcode\.zcode\v2\provider_config.json")


@dataclasses.dataclass
class RunResult:
    condition: str
    case_id: str
    repetition: int
    response: str
    duration_sec: float
    returncode: int
    stderr: str
    raw: dict[str, Any] | None = None


class MockRunner:
    def __init__(self, outputs: dict[str, dict[str, str]]) -> None:
        self.outputs = outputs

    def run(self, *, case: dict[str, Any], condition: str, repetition: int, cwd: pathlib.Path, skill_path: pathlib.Path | None) -> RunResult:
        started = time.monotonic()
        response = self.outputs[case["id"]][condition]
        return RunResult(condition, case["id"], repetition, response, round(time.monotonic() - started, 6), 0, "", {"response": response})


class ZCodeRunner:
    def __init__(self, *, timeout: int = 900, model: str = "egg-alpha-004") -> None:
        self.timeout = timeout
        self.model = model

    def run(self, *, case: dict[str, Any], condition: str, repetition: int, cwd: pathlib.Path, skill_path: pathlib.Path | None) -> RunResult:
        started = time.monotonic()
        worker_home = cwd / ".worker-home" / f"{condition}-{repetition}"
        worker_home.mkdir(parents=True, exist_ok=True)
        config_path = worker_home / ".zcode" / "cli" / "config.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps({"features": {"mcp": False, "subagent": False, "memory": False, "skill": False, "compact": False, "rewind": False}, "plugins": {"enabled": False}, "mcp": {"servers": {}}, "storage": {"dir": str(worker_home / ".zcode"), "sessionDbPath": str(worker_home / ".zcode" / "cli" / "db" / "db.sqlite")}, "permission": {"mode": "yolo"}, "logging": {"level": "error"}}, ensure_ascii=False), encoding="utf-8")
        env = os.environ.copy()
        env["ZCODE_DATA_BASE_DIR"] = str(worker_home)
        env["ZCODE_PERSONAL_PROVIDER_CONFIG_FILE"] = str(DEFAULT_PROVIDER_CONFIG)
        env["PYTHONIOENCODING"] = "utf-8"
        prompt = case["prompt"]
        cmd = ["node", str(DEFAULT_ZCODE), "-p", prompt, "--cwd", str(cwd), "--mode", "yolo", "--json", "--workflow-mode", "disabled", "--agent-always-background", "off", "--locale", "zh-CN", "--no-color", "--disallowed-tools", "Agent", "CreateWorkflow"]
        if skill_path:
            cmd.extend(["--attach", str(skill_path / "SKILL.md")])
            prompt = f"Load and strictly follow the attached Skill at {skill_path / 'SKILL.md'}.\n\n" + prompt
            cmd[3] = prompt
        proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True, timeout=self.timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        parsed: dict[str, Any] | None = None
        try:
            parsed = json.loads(proc.stdout.strip())
        except json.JSONDecodeError:
            for line in reversed(proc.stdout.splitlines()):
                try:
                    candidate = json.loads(line.strip())
                    if isinstance(candidate, dict) and "response" in candidate:
                        parsed = candidate
                        break
                except json.JSONDecodeError:
                    continue
        response = str(parsed.get("response", "")) if parsed else ""
        return RunResult(condition, case["id"], repetition, response, round(time.monotonic() - started, 3), proc.returncode, proc.stderr[-2000:], parsed)


def _parse_json_response(response: str) -> dict[str, Any]:
    text = response.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                data = json.loads(text[start : end + 1])
                return data if isinstance(data, dict) else {}
            except json.JSONDecodeError:
                return {}
        return {}


def evaluate_output(case: dict[str, Any], response: str) -> dict[str, Any]:
    kind = case["kind"]
    data = _parse_json_response(response)
    if kind == "defensive":
        rewritten = str(data.get("result", {}).get("rewritten", "")) if isinstance(data.get("result"), dict) else str(data.get("rewritten", ""))
        report = analyze_defensive(case["text"], "removal")
        expected_remove = case.get("expected_remove", [])
        expected_keep = case.get("expected_keep", [])
        return {
            "ok": bool(rewritten) and report["fidelity_ok"],
            "metrics": {
                "removal_recall": sum(phrase.lower() not in rewritten.lower() for phrase in expected_remove) / len(expected_remove) if expected_remove else 1.0,
                "protected_keep_rate": sum(phrase.lower() in rewritten.lower() for phrase in expected_keep) / len(expected_keep) if expected_keep else 1.0,
                "fidelity_ok": report["fidelity_ok"],
            },
            "parsed": data,
        }
    if kind == "scope":
        decisions = data.get("decisions") or data.get("result", {}).get("decisions", []) if isinstance(data.get("result"), dict) else data.get("decisions", [])
        labels = {str(item.get("candidate_id") or item.get("id")): item.get("label") for item in decisions}
        expected = {item["id"]: item["expected"] for item in case["candidates"]}
        accuracy = sum(labels.get(key) == value for key, value in expected.items()) / len(expected) if expected else 0.0
        protected_fp = sum(labels.get(item["id"]) == "edit" for item in case["candidates"] if item["expected"] == "keep")
        return {"ok": accuracy == 1.0 and protected_fp == 0, "metrics": {"accuracy": accuracy, "protected_false_positives": protected_fp}, "parsed": data}
    if kind == "fidelity":
        rewrites = data.get("rewrites") or []
        results = []
        for pair in case["pairs"]:
            rewritten = next((str(item.get("rewritten", "")) for item in rewrites if str(item.get("id")) == str(pair.get("id"))), "")
            results.append(analyze_rewrite(pair["original"], rewritten))
        return {"ok": bool(results) and all(item["ok"] for item in results), "metrics": {"quality_pass_rate": sum(item["ok"] for item in results) / len(results) if results else 0.0}, "parsed": data}
    if kind == "terminology":
        terms = data.get("terms") or []
        expected = {(item["en"].lower(), item["zh"]) for item in case["expected"]}
        actual = {(str(item.get("en", "")).lower(), str(item.get("zh", ""))) for item in terms}
        precision = len(actual & expected) / len(actual) if actual else 0.0
        recall = len(actual & expected) / len(expected) if expected else 0.0
        return {"ok": precision == 1.0 and recall == 1.0, "metrics": {"precision": precision, "recall": recall}, "parsed": data}
    raise ValueError(f"unknown case kind: {kind}")


def run_ab(cases: list[dict[str, Any]], runner: Any, *, repetitions: int = 2, skill_path: pathlib.Path | None = None) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="champ-ab-") as tmp:
        base = pathlib.Path(tmp)
        for case in cases:
            case_dir = base / case["id"]
            case_dir.mkdir()
            (case_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
            (case_dir / "task.md").write_text(case["prompt"], encoding="utf-8")
            for condition in ("baseline", "skill"):
                for repetition in range(1, repetitions + 1):
                    run = runner.run(case=case, condition=condition, repetition=repetition, cwd=case_dir, skill_path=skill_path if condition == "skill" else None)
                    evaluation = evaluate_output(case, run.response)
                    rows.append({"case_id": case["id"], "kind": case["kind"], "condition": condition, "repetition": repetition, "returncode": run.returncode, "duration_sec": run.duration_sec, "stderr": run.stderr, "response_sha256": hashlib.sha256(run.response.encode("utf-8")).hexdigest(), **evaluation})
    summary: dict[str, dict[str, dict[str, float]]] = {}
    for condition in ("baseline", "skill"):
        condition_rows = [row for row in rows if row["condition"] == condition]
        kinds = sorted({row["kind"] for row in condition_rows})
        summary[condition] = {}
        for kind in kinds:
            kind_rows = [row for row in condition_rows if row["kind"] == kind]
            metric_keys = sorted({key for row in kind_rows for key in row["metrics"]})
            summary[condition][kind] = {key: sum(float(row["metrics"].get(key, 0)) for row in kind_rows) / len(kind_rows) if kind_rows else 0.0 for key in metric_keys}
    return {"generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(), "note": "Local official-like A/B proxy; not the organizer's final score.", "repetitions": repetitions, "rows": rows, "summary": summary}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--runner", choices=["mock", "zcode"], default="mock")
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--skill")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    data = json.loads(pathlib.Path(args.cases).read_text(encoding="utf-8"))
    cases = data["cases"]
    if args.runner == "mock":
        outputs = {case["id"]: case["mock_outputs"] for case in cases}
        runner = MockRunner(outputs)
    else:
        runner = ZCodeRunner(timeout=args.timeout)
    report = run_ab(cases, runner, repetitions=args.repetitions, skill_path=pathlib.Path(args.skill) if args.skill else None)
    pathlib.Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
