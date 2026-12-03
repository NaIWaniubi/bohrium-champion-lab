from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.plugin_sdk import (  # noqa: E402
    FILESYSTEM_READ,
    FILESYSTEM_WRITE,
    Plugin,
    cli_main,
    load_manifest,
)


def _read_jsonl(path: pathlib.Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def create_plugin(*, manifest, plugin_dir):
    plugin = Plugin(manifest, plugin_dir=plugin_dir)

    @plugin.command(
        "plan",
        description="Generate a structured research plan.",
        permissions=(FILESYSTEM_WRITE,),
        arguments=(
            {"name": "goal", "type": "string", "required": True},
            {"name": "output_name", "type": "string", "required": False},
        ),
    )
    def plan(ctx, args):
        goal = str(args["goal"])
        output_name = str(args.get("output_name") or "research-plan")
        subquestions = [
            f"What is the precise scope of: {goal}?",
            "Which sources and datasets can support or refute the claim?",
            "What comparison, baseline, and reproducibility evidence are required?",
            "What limitations or alternative explanations must be reported?",
        ]
        search_queries = [goal, f"{goal} reproducibility benchmark", f"{goal} systematic review"]
        evidence_checklist = [
            "Source identity and version recorded",
            "Claim-to-quote mapping retained",
            "Baseline and gain measured on identical input",
            "Uncertainty and failure modes documented",
        ]
        data = {"goal": goal, "subquestions": subquestions, "search_queries": search_queries, "evidence_checklist": evidence_checklist}
        json_path = ctx.output_dir / f"{output_name}.json"
        md_path = ctx.output_dir / f"{output_name}.md"
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        md = ["# Research Plan", "", f"Goal: {goal}", "", "## Subquestions"] + [f"- {item}" for item in subquestions] + ["", "## Search queries"] + [f"- {item}" for item in search_queries] + ["", "## Evidence checklist"] + [f"- {item}" for item in evidence_checklist]
        md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
        return {"status": "success", "outputs": {"json": json_path.name, "markdown": md_path.name, "plan": data}, "metrics": {"subquestions": len(subquestions), "queries": len(search_queries)}}

    @plugin.command(
        "capture",
        description="Capture and deduplicate literature JSONL records.",
        permissions=(FILESYSTEM_READ, FILESYSTEM_WRITE),
        arguments=(
            {"name": "input", "type": "path", "required": True},
            {"name": "tag", "type": "string", "required": False},
        ),
    )
    def capture(ctx, args):
        rows = _read_jsonl(pathlib.Path(args["input"]))
        seen = set()
        unique = []
        duplicates = 0
        for row in rows:
            key = str(row.get("doi") or row.get("title") or "").lower()
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            row["tag"] = args.get("tag") or row.get("tag") or "reading"
            unique.append(row)
        path = ctx.output_dir / "library.jsonl"
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in unique), encoding="utf-8")
        return {"status": "success", "outputs": {"library": path.name, "records": unique}, "metrics": {"input_records": len(rows), "unique_records": len(unique), "duplicates": duplicates}}

    return plugin


if __name__ == "__main__":
    manifest = load_manifest(pathlib.Path(__file__).with_name("plugin.json"))
    raise SystemExit(cli_main(create_plugin(manifest=manifest, plugin_dir=pathlib.Path(__file__).parent)))
