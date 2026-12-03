"""Self-contained HTML evidence reports with no external assets."""

from __future__ import annotations

import html
import json
from typing import Any


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> str:
    head = "".join(f"<th>{html.escape(label)}</th>" for _, label in columns)
    body = []
    for row in rows:
        cells = "".join(f"<td>{html.escape(str(row.get(key, '')))}</td>" for key, _ in columns)
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def render_report(result: dict[str, Any], benchmark: dict[str, Any] | None = None) -> str:
    evidence_rows = [
        {
            "path": item.get("path", ""),
            "sha256": item.get("sha256", ""),
            "page": item.get("page", ""),
            "quote": item.get("quote", item.get("text", "")),
        }
        for item in result.get("evidence", [])
    ]
    change_rows = result.get("changes", [])
    benchmark_html = ""
    if benchmark:
        benchmark_html = (
            "<h2>Benchmark</h2>"
            + _table(
                [
                    {"metric": key, "skill": value.get("skill", ""), "baseline": value.get("baseline", ""), "delta": value.get("delta", "")}
                    for key, value in benchmark.items()
                    if isinstance(value, dict)
                ],
                [("metric", "Metric"), ("skill", "Skill"), ("baseline", "Baseline"), ("delta", "Delta")],
            )
            + "<details><summary>Raw benchmark JSON</summary><pre>"
            + html.escape(json.dumps(benchmark, ensure_ascii=False, indent=2))
            + "</pre></details>"
        )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Evidence Report — {html.escape(result.get('case_id', ''))}</title>
<style>
body{{font:15px/1.55 system-ui,sans-serif;max-width:1100px;margin:32px auto;padding:0 18px;color:#172033;background:#f7f9fc}}
h1,h2{{color:#102a43}} .card{{background:white;border:1px solid #d9e2ec;border-radius:12px;padding:18px;margin:16px 0}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border:1px solid #d9e2ec;padding:8px;text-align:left;vertical-align:top}}
th{{background:#edf2f7}} pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#0b1220;color:#d9e2ec;padding:12px;border-radius:8px}}
.badge{{display:inline-block;padding:3px 9px;border-radius:999px;background:#e6fffa;color:#065f46;font-weight:600}}
</style></head><body>
<h1>Evidence Report</h1><div class="card"><span class="badge">{html.escape(result.get('status', ''))}</span>
<h2>Case: {html.escape(result.get('case_id', ''))}</h2>
<h3>Outputs</h3><pre>{html.escape(json.dumps(result.get('outputs', {}), ensure_ascii=False, indent=2))}</pre>
<h3>Uncertainty</h3><ul>{''.join('<li>'+html.escape(str(x))+'</li>' for x in result.get('uncertainty', [])) or '<li>None</li>'}</ul></div>
<div class="card"><h2>Evidence</h2>{_table(evidence_rows, [('path','Path'),('sha256','SHA-256'),('page','Page'),('quote','Quote')])}</div>
<div class="card"><h2>Changes</h2>{_table(change_rows, [('operation','Operation'),('path','Path'),('status','Status'),('source','Source')])}</div>
{benchmark_html}
</body></html>"""
