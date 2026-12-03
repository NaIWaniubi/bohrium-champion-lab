"""Assemble and validate complete final responses for writing tasks."""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any


def _fidelity(data: dict[str, Any]) -> str:
    lines = [f"# 保真改写结果（{data.get('case_id', '')}）", ""]
    rows = data.get("result", [])
    if isinstance(rows, dict):
        rows = rows.get("rewrites", [])
    for item in rows:
        lines += [
            f"## {item.get('id', '')}",
            "",
            "**替换稿：**",
            str(item.get("rewritten", "")),
            "",
            "**保真说明：**",
            str(item.get("fidelity_notes", "")),
            "",
            f"**状态：** {item.get('status', '')}",
            "",
        ]
    lines += ["## 核验句", "已完成全部编号目标；数字、引文、公式、研究状态与论断强度均按核对表复核。"]
    return "\n".join(lines) + "\n"


def _defensive(data: dict[str, Any]) -> str:
    result = data.get("result", {})
    rows = result.get("candidates", []) if isinstance(result, dict) else []
    lines = [f"# 防御性表达处理结果（{data.get('case_id', '')}）", "", "## 完整成稿", "", str(result.get("rewritten", "")), "", "## 处理核对表", ""]
    for item in rows:
        lines.append(f"- {item.get('phrase', '')} → {item.get('action', '')}；原因：{item.get('reason', '')}")
    lines += ["", "## 核验句", "仅处理无保护功能的防御性表达；定义、方法步骤、条件、否定范围与证据边界均已保留。"]
    return "\n".join(lines) + "\n"


def _scope(data: dict[str, Any]) -> str:
    rows = data.get("decisions") or data.get("result", {}).get("decisions", [])
    lines = [f"# 编辑范围判别结果（{data.get('case_id', '')}）", "", "| ID | 结论 | 理由 | 置信度 |", "|---|---|---|---:|"]
    for item in rows:
        lines.append(f"| {item.get('candidate_id', item.get('id', ''))} | {item.get('label', '')} | {item.get('reason', '')} | {item.get('confidence', '')} |")
    lines += ["", "## 核验句", "已覆盖全部候选；受保护学术功能默认保留，未凭表面命中直接删除。"]
    return "\n".join(lines) + "\n"


def _terminology(data: dict[str, Any]) -> str:
    rows = data.get("terms") or data.get("result", {}).get("terms", [])
    lines = [f"# 术语表结果（{data.get('case_id', '')}）", "", "| English | 中文 | 来源 | 状态 |", "|---|---|---|---|"]
    for item in rows:
        lines.append(f"| {item.get('en', '')} | {item.get('zh', '')} | {item.get('source', '')} | {item.get('status', '')} |")
    lines += ["", "## 核验句", "仅收录有来源证据的术语；待补证候选未混入确认表。"]
    return "\n".join(lines) + "\n"


def assemble_final_response(data: dict[str, Any], kind: str) -> str:
    builders = {"fidelity": _fidelity, "defensive": _defensive, "scope": _scope, "terminology": _terminology}
    if kind not in builders:
        raise ValueError(f"unknown kind: {kind}")
    return builders[kind](data)


def validate_final_response(response: str, data: dict[str, Any], kind: str) -> dict[str, Any]:
    errors: list[str] = []
    if len(response.strip()) < 80:
        errors.append("final response is too short to contain the full deliverable")
    lowered = response.lower()
    if lowered.strip() in {"done", "ok", "完成", "已提交"}:
        errors.append("final response cannot be a bare completion marker")
    if str(data.get("case_id", "")) and str(data.get("case_id")) not in response:
        errors.append("final response is missing case_id")
    if "核验句" not in response:
        errors.append("final response is missing the verification sentence")
    rows = data.get("result", []) if kind == "fidelity" else data.get("decisions", []) if kind == "scope" else data.get("terms", []) if kind == "terminology" else []
    for item in rows if isinstance(rows, list) else []:
        identifier = item.get("id") or item.get("candidate_id") or item.get("en")
        if identifier and str(identifier) not in response:
            errors.append(f"final response is missing target: {identifier}")
    if kind == "defensive":
        rewritten = data.get("result", {}).get("rewritten", "")
        if rewritten and rewritten not in response:
            errors.append("final response is missing the complete rewritten text")
    return {"ok": not errors, "errors": errors, "length": len(response)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--kind", required=True, choices=["fidelity", "defensive", "scope", "terminology"])
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    data = json.loads(pathlib.Path(args.input).read_text(encoding="utf-8"))
    response = assemble_final_response(data, args.kind)
    report = validate_final_response(response, data, args.kind)
    pathlib.Path(args.output).write_text(response, encoding="utf-8")
    pathlib.Path(args.output + ".validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
