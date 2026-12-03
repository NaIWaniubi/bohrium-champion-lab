import pathlib

import pytest

from engine.validate_bundle import BundleError, validate_bundle


def _bundle(tmp_path: pathlib.Path) -> pathlib.Path:
    root = tmp_path / "bundle"
    root.mkdir()
    (root / "SKILL.md").write_text("---\nname: demo\ndescription: demo skill\n---\n# Demo\n", encoding="utf-8")
    (root / "GITHUB_URL.txt").write_text("https://github.com/example/demo\n", encoding="utf-8")
    return root


def test_validate_bundle_ok(tmp_path: pathlib.Path):
    report = validate_bundle(_bundle(tmp_path))
    assert report["ok"]
    assert report["files"] == 2


def test_validate_bundle_missing_and_invalid(tmp_path: pathlib.Path):
    root = _bundle(tmp_path)
    (root / "GITHUB_URL.txt").unlink()
    report = validate_bundle(root)
    assert not report["ok"]
    assert any("GITHUB_URL" in error for error in report["errors"])

    (root / "GITHUB_URL.txt").write_text("not-a-url\n", encoding="utf-8")
    report = validate_bundle(root)
    assert not report["ok"]
    assert any("invalid GitHub" in error for error in report["errors"])


def test_validate_bundle_limits(tmp_path: pathlib.Path):
    root = _bundle(tmp_path)
    for i in range(51):
        (root / f"f{i}.txt").write_text("x", encoding="utf-8")
    report = validate_bundle(root)
    assert not report["ok"]
    assert any("too many files" in error for error in report["errors"])
