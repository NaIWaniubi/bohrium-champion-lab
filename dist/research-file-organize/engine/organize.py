"""Auditable, idempotent file organization with deduplication and rollback."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
from dataclasses import dataclass
from typing import Any, Callable

from .evidence import EvidenceJournal, atomic_write_json, sha256_file


@dataclass(frozen=True)
class OrganizationPlan:
    operations: tuple[dict[str, Any], ...]
    duplicates: tuple[dict[str, Any], ...]
    versions: tuple[dict[str, Any], ...]


def normalize_title(title: str) -> str:
    title = title.lower()
    title = re.sub(r"\b(v(?:ersion)?\s*)?\d+(?:\.\d+)*\b", "", title)
    title = re.sub(r"\b(final|draft|copy|revised|preprint|camera[_-]?ready)\b", "", title)
    return re.sub(r"[^a-z0-9\u3400-\u9fff]+", "", title)


class FileOrganizer:
    def __init__(self, source: str | os.PathLike[str], output: str | os.PathLike[str]) -> None:
        self.source = pathlib.Path(source)
        self.output = pathlib.Path(output)
        self.journal_path = self.output / ".bohrium-organizer-journal.jsonl"
        self.marker_path = self.output / ".bohrium-organized"

    def _files(self) -> list[pathlib.Path]:
        return sorted(path for path in self.source.rglob("*") if path.is_file())

    def plan(
        self,
        *,
        classify: Callable[[pathlib.Path, dict[str, Any]], str],
        name: Callable[[pathlib.Path, dict[str, Any]], str],
        metadata: Callable[[pathlib.Path], dict[str, Any]] | None = None,
    ) -> OrganizationPlan:
        if not self.source.is_dir():
            raise FileNotFoundError(self.source)
        metadata_fn = metadata or (lambda _path: {})
        seen_hash: dict[str, pathlib.Path] = {}
        duplicates: list[dict[str, Any]] = []
        operations: list[dict[str, Any]] = []
        families: dict[str, list[dict[str, Any]]] = {}

        for path in self._files():
            digest = sha256_file(path)
            meta = metadata_fn(path)
            rel = path.relative_to(self.source).as_posix()
            if digest in seen_hash:
                duplicates.append({"path": rel, "sha256": digest, "duplicate_of": seen_hash[digest].name})
                continue
            seen_hash[digest] = path
            category = str(classify(path, meta)).strip() or "uncategorized"
            filename = str(name(path, meta)).strip() or path.name
            filename = re.sub(r"[<>:\"/\\|?*]", "_", filename)
            target = self.output / category / filename
            operation = {
                "source": rel,
                "target": target.relative_to(self.output).as_posix(),
                "category": category,
                "sha256": digest,
                "bytes": path.stat().st_size,
                "metadata": meta,
            }
            operations.append(operation)
            title = str(meta.get("title") or path.stem)
            key = f"{normalize_title(title)}:{meta.get('year', '')}"
            families.setdefault(key, []).append(operation)

        versions = tuple(
            {"family": key, "members": [item["source"] for item in items]}
            for key, items in families.items()
            if len(items) > 1
        )
        return OrganizationPlan(tuple(operations), tuple(duplicates), versions)

    def apply(self, plan: OrganizationPlan, *, mode: str = "copy") -> dict[str, Any]:
        if mode not in {"copy", "move"}:
            raise ValueError("mode must be copy or move")
        self.output.mkdir(parents=True, exist_ok=True)
        applied: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        with EvidenceJournal(self.journal_path) as journal:
            for op in plan.operations:
                src = self.source / op["source"]
                dst = self.output / op["target"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                before = sha256_file(dst) if dst.is_file() else None
                if before == op["sha256"]:
                    skipped.append({"target": op["target"], "reason": "already_present"})
                    journal.record("skip", path=op["target"], before_sha256=before, after_sha256=before, status="skipped")
                    continue
                if dst.exists():
                    raise FileExistsError(f"refusing to overwrite different file: {dst}")
                if mode == "copy":
                    shutil.copy2(src, dst)
                else:
                    shutil.move(str(src), str(dst))
                after = sha256_file(dst)
                if after != op["sha256"]:
                    raise IOError(f"hash mismatch after {mode}: {dst}")
                sidecar = dst.with_name(dst.name + ".meta.json")
                atomic_write_json(sidecar, {**op["metadata"], "source": op["source"], "sha256": op["sha256"]})
                journal.record(
                    mode,
                    path=op["target"],
                    before_sha256=before,
                    after_sha256=after,
                    details={"source": op["source"], "bytes": op["bytes"]},
                )
                applied.append(op)
        atomic_write_json(
            self.marker_path,
            {
                "version": 1,
                "mode": mode,
                "applied": len(applied),
                "skipped": len(skipped),
                "duplicates": len(plan.duplicates),
                "version_families": len(plan.versions),
            },
        )
        return {"applied": applied, "skipped": skipped, "duplicates": list(plan.duplicates), "versions": list(plan.versions)}

    def rollback(self) -> dict[str, Any]:
        if not self.journal_path.is_file():
            raise FileNotFoundError(self.journal_path)
        restored: list[str] = []
        removed: list[str] = []
        rows = [json.loads(line) for line in self.journal_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in reversed(rows):
            if row.get("status") != "ok":
                continue
            target = self.output / row["path"]
            source = self.source / row["details"]["source"]
            if row["operation"] == "move" and target.is_file():
                source.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target), str(source))
                restored.append(row["path"])
            elif row["operation"] == "copy" and target.is_file():
                target.unlink()
                sidecar = target.with_name(target.name + ".meta.json")
                if sidecar.is_file():
                    sidecar.unlink()
                removed.append(row["path"])
        if self.marker_path.is_file():
            self.marker_path.unlink()
        return {"restored": restored, "removed": removed}
