#!/usr/bin/env python3
"""Build local Skill bundles; never uploads or submits anything."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.validate_bundle import validate_bundle  # noqa: E402

COMMON = [
    "__init__.py",
    "budget.py",
    "observability.py",
    "evidence.py",
    "contracts.py",
    "report.py",
    "extract.py",
    "index.py",
    "runner.py",
]
SKILLS = {
    "research-file-search": ["benchmark.py", "search_skill.py"],
    "literature-screening": ["screening.py"],
    "research-file-organize": ["organize.py", "organize_skill.py"],
    "literature-review": ["litreview.py"],
    "multi-document-compare": ["compare.py"],
    "literature-knowledge-graph": ["knowledge_graph.py"],
    "research-document-analysis": ["document_analysis.py"],
    "graphics-qa": ["graphics_qa.py"],
    "ppt-template-adapter": ["ppt_template.py"],
    "academic-review": ["review.py"],
    "academic-writing-cleanup": ["writing.py"],
    "fidelity-rewrite": ["fidelity_rewrite.py", "writing.py", "writing_quality.py"],
    "defensive-expression-rewrite": ["defensive.py", "writing.py", "writing_quality.py"],
    "editing-scope-classifier": ["scope_classifier.py"],
    "research-data-analysis": ["analyze.py"],
    "research-data-visualization": ["charts.py"],
    "academic-ppt": ["ppt.py"],
    "experiment-design": ["experiment.py"],
    "bilingual-terminology-builder": ["terminology.py"],
    "academic-translation-validator": ["translation.py", "writing.py"],
    "research-data-cleaning": ["clean.py"],
}


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(skill: str, dist: pathlib.Path, github_base: str) -> dict:
    source = ROOT / "skills" / skill
    target = dist / skill
    github_url = github_base.rstrip("/") + "/tree/main/skills/" + skill
    if target.exists():
        shutil.rmtree(target)
    (target / "engine").mkdir(parents=True)
    shutil.copy2(source / "SKILL.md", target / "SKILL.md")
    shutil.copy2(source / "options.json", target / "options.json")
    for name in COMMON + SKILLS[skill]:
        shutil.copy2(ROOT / "engine" / name, target / "engine" / name)
    (target / "GITHUB_URL.txt").write_text(github_url + "\n", encoding="utf-8")
    report = validate_bundle(target)
    report["root"] = "."
    manifest = {
        "skill": skill,
        "github_url": github_url,
        "published": False,
        "files": [
            {"path": path.relative_to(target).as_posix(), "bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in sorted(target.rglob("*"))
            if path.is_file()
        ],
        "validation": report,
    }
    (target / "bundle-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default=str(ROOT / "dist"))
    parser.add_argument("--github-base", default="https://github.com/NaIWaniubi/bohrium-champion-lab")
    parser.add_argument("--skill", choices=sorted(SKILLS), action="append")
    args = parser.parse_args()
    dist = pathlib.Path(args.dist)
    dist.mkdir(parents=True, exist_ok=True)
    selected = args.skill or sorted(SKILLS)
    manifests = [build(skill, dist, args.github_base) for skill in selected]
    plugin_dist = dist / "plugins"
    plugin_dist.mkdir(parents=True, exist_ok=True)
    from engine.plugin_sdk import package_plugin
    for plugin_name in ("personal-research-flow", "team-reading-queue"):
        package_plugin(ROOT / "plugins" / plugin_name, plugin_dist / f"{plugin_name}.zip")
    print(json.dumps({"dist": str(dist), "skills": manifests}, ensure_ascii=False, indent=2))
    return 0 if all(item["validation"]["ok"] for item in manifests) else 1


if __name__ == "__main__":
    raise SystemExit(main())
