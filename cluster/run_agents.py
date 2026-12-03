#!/usr/bin/env python3
"""Small, robust local cluster runner for headless ZCode workers.

Each job is an independent prompt. The runner deliberately avoids the Agent tool
and the Fleet MCP server: on this host those paths intermittently kill the parent
runtime. Direct child processes are isolated, logged, retried, and bounded.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_ZCODE = pathlib.Path(r"F:\ZCode\resources\glm\zcode.cjs")
DEFAULT_PROVIDER_CONFIG = pathlib.Path(r"E:\myzcode\.zcode\v2\provider_config.json")
DEFAULT_WORKER_HOME = ROOT / "worker-home"
DEFAULT_WORK_CWD = ROOT


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def parse_final_json(text: str) -> dict[str, Any] | None:
    """Return the last JSON object that looks like a headless CLI result."""
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, dict) and ("response" in obj or "sessionId" in obj):
                return obj
        except json.JSONDecodeError:
            pass
    candidates: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{") or not line.endswith("}"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and ("response" in obj or "sessionId" in obj):
            candidates.append(obj)
    return candidates[-1] if candidates else None


def run_one(job: dict[str, Any], args: argparse.Namespace, run_dir: pathlib.Path) -> dict[str, Any]:
    job_id = str(job["id"])
    prompt = str(job["prompt"])
    job_dir = run_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    worker_home = DEFAULT_WORKER_HOME / job_id
    worker_home.mkdir(parents=True, exist_ok=True)
    config_path = worker_home / ".zcode" / "cli" / "config.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(
            {
                "features": {
                    "mcp": False,
                    "subagent": False,
                    "memory": False,
                    "skill": False,
                    "compact": False,
                    "rewind": False,
                },
                "plugins": {"enabled": False},
                "mcp": {"servers": {}},
                "storage": {
                    "dir": str(worker_home / ".zcode"),
                    "sessionDbPath": str(worker_home / ".zcode" / "cli" / "db" / "db.sqlite"),
                },
                "permission": {"mode": "yolo"},
                "logging": {"level": "error"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    env = os.environ.copy()
    env["ZCODE_DATA_BASE_DIR"] = str(worker_home)
    env["ZCODE_PERSONAL_PROVIDER_CONFIG_FILE"] = str(DEFAULT_PROVIDER_CONFIG)
    env["PYTHONIOENCODING"] = "utf-8"

    cmd = [
        "node",
        str(DEFAULT_ZCODE),
        "-p",
        prompt,
        "--cwd",
        str(job.get("cwd", DEFAULT_WORK_CWD)),
        "--mode",
        "yolo",
        "--json",
        "--workflow-mode",
        "disabled",
        "--agent-always-background",
        "off",
        "--locale",
        "zh-CN",
        "--no-color",
        "--disallowed-tools",
        "Agent",
        "CreateWorkflow",
    ]

    started = time.monotonic()
    started_at = now_iso()
    last_error = ""
    for attempt in range(1, args.retries + 2):
        stdout_path = job_dir / f"attempt-{attempt}.stdout.log"
        stderr_path = job_dir / f"attempt-{attempt}.stderr.log"
        try:
            with stdout_path.open("w", encoding="utf-8") as out, stderr_path.open("w", encoding="utf-8") as err:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(job.get("cwd", DEFAULT_WORK_CWD)),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                try:
                    code = proc.wait(timeout=args.timeout)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    last_error = f"timeout after {args.timeout}s"
                    continue
            stdout = stdout_path.read_text(encoding="utf-8", errors="replace")
            stderr = stderr_path.read_text(encoding="utf-8", errors="replace")
            parsed = parse_final_json(stdout)
            if code == 0 and parsed and parsed.get("response"):
                return {
                    "id": job_id,
                    "status": "done",
                    "attempt": attempt,
                    "startedAt": started_at,
                    "finishedAt": now_iso(),
                    "durationSec": round(time.monotonic() - started, 2),
                    "sessionId": parsed.get("sessionId"),
                    "response": parsed.get("response"),
                    "usage": parsed.get("usage"),
                    "stdoutFile": str(stdout_path),
                    "stderrFile": str(stderr_path),
                }
            last_error = f"exit={code}; stderr={stderr[-800:]}; parsed={bool(parsed)}"
        except Exception as exc:  # noqa: BLE001 - cluster must record every failure
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(min(5 * attempt, 20))

    return {
        "id": job_id,
        "status": "failed",
        "attempts": args.retries + 1,
        "startedAt": started_at,
        "finishedAt": now_iso(),
        "durationSec": round(time.monotonic() - started, 2),
        "error": last_error,
        "jobDir": str(job_dir),
    }


def write_report(results: list[dict[str, Any]], run_dir: pathlib.Path) -> None:
    (run_dir / "results.json").write_text(
        json.dumps({"generatedAt": now_iso(), "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    lines = ["# Local cluster report", "", f"Generated: {now_iso()}", ""]
    for item in results:
        lines += [f"## {item['id']} — {item['status']}", ""]
        if item["status"] == "done":
            lines += [str(item.get("response", "")), ""]
        else:
            lines += [f"Error: {item.get('error', '')}", ""]
    (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", required=True, help="JSON file: list of {id, prompt, cwd?}")
    parser.add_argument("--max-parallel", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=900, help="seconds per attempt")
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--run-dir", default="")
    args = parser.parse_args()

    jobs = json.loads(pathlib.Path(args.jobs).read_text(encoding="utf-8"))
    if not isinstance(jobs, list) or not jobs:
        raise SystemExit("jobs file must be a non-empty JSON list")
    ids = [str(j["id"]) for j in jobs]
    if len(ids) != len(set(ids)):
        raise SystemExit("job ids must be unique")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = pathlib.Path(args.run_dir) if args.run_dir else ROOT / "cluster" / "runs" / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8")

    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.max_parallel) as pool:
        futures = {pool.submit(run_one, job, args, run_dir): job for job in jobs}
        for fut in concurrent.futures.as_completed(futures):
            item = fut.result()
            results.append(item)
            print(f"[{item['status']}] {item['id']} ({item.get('durationSec', 0)}s)", flush=True)
            if item["status"] == "done":
                preview = str(item.get("response", "")).replace("\n", " ")[:240]
                print(f"  {preview}", flush=True)
            else:
                print(f"  {item.get('error', '')}", flush=True)

    results.sort(key=lambda x: ids.index(x["id"]))
    write_report(results, run_dir)
    print(f"RUN_DIR={run_dir}", flush=True)
    return 0 if all(x["status"] == "done" for x in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
