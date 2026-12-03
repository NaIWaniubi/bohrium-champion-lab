from __future__ import annotations

import datetime as dt
import json
import pathlib
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.plugin_sdk import FILESYSTEM_READ, FILESYSTEM_WRITE, Plugin, cli_main, load_manifest  # noqa: E402


def _read_queue(path: pathlib.Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_queue(path: pathlib.Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def create_plugin(*, manifest, plugin_dir):
    plugin = Plugin(manifest, plugin_dir=plugin_dir)

    @plugin.command("add", description="Add a paper.", permissions=(FILESYSTEM_READ, FILESYSTEM_WRITE), arguments=({"name": "title", "type": "string", "required": True}, {"name": "doi", "type": "string", "required": False}, {"name": "priority", "type": "integer", "required": False}, {"name": "tag", "type": "string", "required": False}, {"name": "queue", "type": "path", "required": True}))
    def add(ctx, args):
        path = pathlib.Path(args["queue"])
        rows = _read_queue(path)
        item = {"id": uuid.uuid4().hex[:12], "title": args["title"], "doi": args.get("doi", ""), "priority": int(args.get("priority", 1)), "tag": args.get("tag", "general"), "status": "queued", "progress": 0, "created_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        rows.append(item)
        _write_queue(path, rows)
        return {"status": "success", "outputs": {"item": item}, "metrics": {"total": len(rows)}}

    @plugin.command("claim", description="Claim the highest-priority queued paper.", permissions=(FILESYSTEM_READ, FILESYSTEM_WRITE), arguments=({"name": "assignee", "type": "string", "required": True}, {"name": "queue", "type": "path", "required": True}))
    def claim(ctx, args):
        path = pathlib.Path(args["queue"])
        rows = _read_queue(path)
        candidates = [row for row in rows if row.get("status") == "queued"]
        if not candidates:
            return {"status": "partial", "outputs": {}, "metrics": {"total": len(rows)}, "uncertainties": ["no queued items"]}
        item = max(candidates, key=lambda row: int(row.get("priority", 0)))
        item["status"] = "reading"
        item["assignee"] = args["assignee"]
        _write_queue(path, rows)
        return {"status": "success", "outputs": {"item": item}, "metrics": {"total": len(rows)}}

    @plugin.command("update", description="Update a reading item.", permissions=(FILESYSTEM_READ, FILESYSTEM_WRITE), arguments=({"name": "id", "type": "string", "required": True}, {"name": "status", "type": "string", "required": True}, {"name": "progress", "type": "integer", "required": False}, {"name": "note", "type": "string", "required": False}, {"name": "queue", "type": "path", "required": True}))
    def update(ctx, args):
        path = pathlib.Path(args["queue"])
        rows = _read_queue(path)
        item = next((row for row in rows if row.get("id") == args["id"]), None)
        if item is None:
            raise ValueError(f"item not found: {args['id']}")
        item["status"] = args["status"]
        item["progress"] = int(args.get("progress", item.get("progress", 0)))
        if args.get("note"):
            item["note"] = args["note"]
        _write_queue(path, rows)
        return {"status": "success", "outputs": {"item": item}, "metrics": {"total": len(rows)}}

    @plugin.command("digest", description="Write a reading digest.", permissions=(FILESYSTEM_READ, FILESYSTEM_WRITE), arguments=({"name": "queue", "type": "path", "required": True},))
    def digest(ctx, args):
        rows = _read_queue(pathlib.Path(args["queue"]))
        done = sum(row.get("status") == "done" for row in rows)
        data = {"total": len(rows), "done": done, "items": rows}
        (ctx.output_dir / "reading-digest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        md = ["# Reading Digest", "", f"Total: {len(rows)}; done: {done}", ""] + [f"- [{row.get('status')}] {row.get('title')} ({row.get('assignee', 'unassigned')})" for row in rows]
        (ctx.output_dir / "reading-digest.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        return {"status": "success", "outputs": {"json": "reading-digest.json", "markdown": "reading-digest.md"}, "metrics": {"total": len(rows), "done": done}}

    return plugin


if __name__ == "__main__":
    manifest = load_manifest(pathlib.Path(__file__).with_name("plugin.json"))
    raise SystemExit(cli_main(create_plugin(manifest=manifest, plugin_dir=pathlib.Path(__file__).parent)))
