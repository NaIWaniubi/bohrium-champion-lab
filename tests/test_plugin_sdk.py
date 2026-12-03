from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import zipfile

import pytest

from engine.plugin_sdk import (
    FILESYSTEM_READ,
    FILESYSTEM_WRITE,
    KNOWN_PERMISSIONS,
    TELEMETRY_WRITE,
    CommandRegistry,
    ManifestError,
    PermissionDeniedError,
    Plugin,
    PluginManifest,
    load_manifest,
    load_plugin,
    make_redacted_sample,
    package_plugin,
    validate_manifest,
    verify_plugin_package,
)


ROOT = pathlib.Path(__file__).resolve().parents[1]
PERSONAL_PLUGIN = ROOT / "plugins" / "personal-research-flow"
TEAM_PLUGIN = ROOT / "plugins" / "team-reading-queue"


def valid_manifest_data() -> dict:
    return {
        "schema_version": 1,
        "id": "example-plugin",
        "name": "Example Plugin",
        "version": "0.1.0",
        "description": "A minimal plugin used by SDK tests.",
        "entrypoint": "plugin.py:create_plugin",
        "permissions": [FILESYSTEM_READ, FILESYSTEM_WRITE, TELEMETRY_WRITE],
        "commands": [
            {
                "name": "echo",
                "description": "Return a small structured result.",
                "handler": "echo_command",
                "permissions": [FILESYSTEM_READ],
                "arguments": [
                    {"name": "text", "type": "string", "required": True, "help": "Text to echo."}
                ],
            }
        ],
        "telemetry": {"enabled": True, "sink": "jsonl", "redact": True},
        "samples": ["samples/input.json"],
    }


def test_validate_manifest_normalizes_and_rejects_invalid_declarations() -> None:
    normalized = validate_manifest(valid_manifest_data())
    assert normalized["id"] == "example-plugin"
    assert normalized["commands"][0]["arguments"][0]["name"] == "text"
    assert set(normalized["permissions"]) <= KNOWN_PERMISSIONS

    manifest = PluginManifest.from_dict(valid_manifest_data())
    assert manifest.commands[0].name == "echo"
    assert manifest.commands[0].arguments[0].required is True
    assert manifest.to_dict()["telemetry"]["enabled"] is True

    bad_permission = valid_manifest_data()
    bad_permission["permissions"] = ["filesystem.everything"]
    with pytest.raises(ManifestError, match="permission"):
        validate_manifest(bad_permission)

    duplicate_command = valid_manifest_data()
    duplicate_command["commands"].append(dict(duplicate_command["commands"][0]))
    with pytest.raises(ManifestError, match="duplicate"):
        validate_manifest(duplicate_command)

    bad_version = valid_manifest_data()
    bad_version["version"] = "latest"
    with pytest.raises(ManifestError, match="version"):
        validate_manifest(bad_version)

    bad_handler = valid_manifest_data()
    bad_handler["commands"][0]["handler"] = "not a handler"
    with pytest.raises(ManifestError, match="handler"):
        validate_manifest(bad_handler)


def test_command_registry_and_permission_enforcement(tmp_path: pathlib.Path) -> None:
    registry = CommandRegistry()

    @registry.command(
        "echo",
        description="Echo text.",
        permissions=(FILESYSTEM_READ,),
        arguments=({"name": "text", "type": "string", "required": True},),
    )
    def echo(ctx, args):
        return {"status": "success", "outputs": {"text": args["text"]}, "metrics": {}}

    assert registry.names() == ("echo",)
    plugin = Plugin(PluginManifest.from_dict(valid_manifest_data()), registry=registry)
    result = plugin.execute(
        "echo",
        {"text": "hello"},
        output_dir=tmp_path,
        granted_permissions={FILESYSTEM_READ},
    )
    assert result["outputs"]["text"] == "hello"

    with pytest.raises(PermissionDeniedError, match="filesystem.read"):
        plugin.execute(
            "echo",
            {"text": "hello"},
            output_dir=tmp_path,
            granted_permissions=set(),
        )

    with pytest.raises(ValueError, match="already registered"):
        registry.command("echo", description="Duplicate echo.")(lambda ctx, args: {})


def test_telemetry_is_jsonl_and_redacts_sensitive_values(tmp_path: pathlib.Path) -> None:
    plugin = load_plugin(PERSONAL_PLUGIN)
    log_path = tmp_path / "telemetry.jsonl"
    result = plugin.execute(
        "plan",
        {"goal": "设计一个可复现的文献综述流程", "output_name": "plan"},
        output_dir=tmp_path,
        telemetry_path=log_path,
    )
    assert result["status"] == "success"
    rows = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["event"] == "command_started"
    assert rows[-1]["event"] == "command_finished"
    assert rows[-1]["status"] == "success"
    assert all(row["plugin_id"] == "personal-research-flow" for row in rows)

    sample = make_redacted_sample(
        {
            "email": "researcher@example.org",
            "phone": "+86 138 0013 8000",
            "nested": {"api_token": "sk-test-secret", "title": "Visible title"},
            "items": [{"password": "secret", "count": 3}],
        }
    )
    assert sample["email"] == "[REDACTED_EMAIL]"
    assert sample["phone"] == "[REDACTED_PHONE]"
    assert sample["nested"]["api_token"] == "[REDACTED]"
    assert sample["nested"]["title"] == "Visible title"
    assert sample["items"][0]["count"] == 3


def test_package_plugin_creates_verified_zip_and_excludes_runtime_files(tmp_path: pathlib.Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "plugin.json").write_text(json.dumps(valid_manifest_data()), encoding="utf-8")
    (source / "plugin.py").write_text("def create_plugin():\n    return None\n", encoding="utf-8")
    (source / "samples").mkdir()
    (source / "samples" / "input.json").write_text('{"ok": true}\n', encoding="utf-8")
    (source / "__pycache__").mkdir()
    (source / "__pycache__" / "plugin.pyc").write_bytes(b"cache")
    (source / "telemetry.jsonl").write_text('{"event": "old"}\n', encoding="utf-8")

    archive = package_plugin(source, tmp_path / "example-plugin.zip")
    assert archive.is_file()
    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
    assert "plugin.json" in names
    assert "plugin.py" in names
    assert "samples/input.json" in names
    assert "__pycache__/plugin.pyc" not in names
    assert "telemetry.jsonl" not in names

    verified = verify_plugin_package(archive)
    assert verified["manifest"]["id"] == "example-plugin"
    assert "plugin.py" in verified["files"]


def test_personal_research_plugin_plan_and_capture(tmp_path: pathlib.Path) -> None:
    plugin = load_plugin(PERSONAL_PLUGIN)
    plan_dir = tmp_path / "plan"
    plan = plugin.execute(
        "plan",
        {"goal": "评估检索增强生成在科研文献综述中的可复现性", "output_name": "research-plan"},
        output_dir=plan_dir,
    )
    assert plan["status"] == "success"
    assert (plan_dir / "research-plan.json").is_file()
    assert (plan_dir / "research-plan.md").is_file()
    plan_data = json.loads((plan_dir / "research-plan.json").read_text(encoding="utf-8"))
    assert len(plan_data["subquestions"]) >= 3
    assert len(plan_data["search_queries"]) >= 2
    assert plan_data["evidence_checklist"]

    capture_dir = tmp_path / "capture"
    capture = plugin.execute(
        "capture",
        {
            "input": str(PERSONAL_PLUGIN / "samples" / "captures.jsonl"),
            "tag": "reading",
        },
        output_dir=capture_dir,
    )
    assert capture["status"] == "success"
    assert capture["metrics"]["input_records"] == 3
    assert capture["metrics"]["unique_records"] == 2
    assert capture["metrics"]["duplicates"] == 1
    library = [json.loads(line) for line in (capture_dir / "library.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(library) == 2
    assert library[0]["doi"] == "10.1000/alpha"
    assert (capture_dir / "telemetry.jsonl").is_file()


def test_team_reading_plugin_full_workflow(tmp_path: pathlib.Path) -> None:
    plugin = load_plugin(TEAM_PLUGIN)
    queue = tmp_path / "queue.jsonl"
    output_dir = tmp_path / "out"

    first = plugin.execute(
        "add",
        {
            "title": "Retrieval-Augmented Generation for Literature Review",
            "doi": "10.1000/alpha",
            "priority": 2,
            "tag": "methods",
            "queue": str(queue),
        },
        output_dir=output_dir,
    )
    second = plugin.execute(
        "add",
        {
            "title": "Reproducible Research Workflows",
            "doi": "10.1000/beta",
            "priority": 5,
            "tag": "workflow",
            "queue": str(queue),
        },
        output_dir=output_dir,
    )
    assert first["outputs"]["item"]["id"] != second["outputs"]["item"]["id"]

    claimed = plugin.execute("claim", {"assignee": "lab-member", "queue": str(queue)}, output_dir=output_dir)
    assert claimed["status"] == "success"
    assert claimed["outputs"]["item"]["title"] == "Reproducible Research Workflows"
    assert claimed["outputs"]["item"]["status"] == "reading"

    updated = plugin.execute(
        "update",
        {
            "id": claimed["outputs"]["item"]["id"],
            "status": "done",
            "progress": 100,
            "note": "Discussed in weekly meeting.",
            "queue": str(queue),
        },
        output_dir=output_dir,
    )
    assert updated["outputs"]["item"]["status"] == "done"

    digest = plugin.execute("digest", {"queue": str(queue)}, output_dir=output_dir)
    assert digest["status"] == "success"
    assert digest["metrics"]["total"] == 2
    assert digest["metrics"]["done"] == 1
    assert (output_dir / "reading-digest.json").is_file()
    assert (output_dir / "reading-digest.md").is_file()
    assert (output_dir / "telemetry.jsonl").is_file()


def test_example_manifests_are_valid_and_samples_are_safe() -> None:
    for plugin_dir in (PERSONAL_PLUGIN, TEAM_PLUGIN):
        manifest = load_manifest(plugin_dir / "plugin.json")
        assert manifest.id == plugin_dir.name
        assert manifest.commands
        assert manifest.permissions
        for sample in manifest.samples:
            sample_path = plugin_dir / sample
            assert sample_path.is_file()
            text = sample_path.read_text(encoding="utf-8")
            assert "sk-live-" not in text
            assert "password=" not in text.lower()


def test_personal_plugin_cli_runs_end_to_end(tmp_path: pathlib.Path) -> None:
    output_dir = tmp_path / "cli-output"
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [
            sys.executable,
            str(PERSONAL_PLUGIN / "plugin.py"),
            "plan",
            "--goal",
            "构建可复核的个人科研计划",
            "--output-dir",
            str(output_dir),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert (output_dir / "research-plan.json").is_file()
    assert (output_dir / "telemetry.jsonl").is_file()
