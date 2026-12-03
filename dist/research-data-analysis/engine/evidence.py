"""Evidence, hashing, atomic writes, and rollback journals."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import tempfile
from typing import Any, Iterable


def sha256_file(path: str | os.PathLike[str], chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_manifest(root: str | os.PathLike[str], exclude: Iterable[str] = ()) -> list[dict[str, Any]]:
    root_path = pathlib.Path(root)
    excluded = {str(item).replace("\\", "/").rstrip("/") for item in exclude}
    rows: list[dict[str, Any]] = []
    for path in sorted(root_path.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root_path).as_posix()
        if any(rel == item or rel.startswith(item + "/") for item in excluded):
            continue
        stat = path.stat()
        rows.append(
            {
                "path": rel,
                "bytes": stat.st_size,
                "sha256": sha256_file(path),
            }
        )
    return rows


def atomic_write_bytes(path: str | os.PathLike[str], data: bytes) -> None:
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def atomic_write_text(path: str | os.PathLike[str], text: str, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def atomic_write_json(path: str | os.PathLike[str], data: Any, *, indent: int = 2) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent) + "\n")


class EvidenceJournal:
    """Append-only JSONL journal for reversible, auditable operations."""

    def __init__(self, path: str | os.PathLike[str], case_id: str = "") -> None:
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.case_id = case_id
        self._handle = self.path.open("a", encoding="utf-8")

    def record(
        self,
        operation: str,
        *,
        path: str = "",
        before_sha256: str | None = None,
        after_sha256: str | None = None,
        status: str = "ok",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = {
            "case_id": self.case_id,
            "operation": operation,
            "path": path,
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
            "status": status,
            "details": details or {},
        }
        self._handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        self._handle.flush()
        return row

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.close()

    def __enter__(self) -> "EvidenceJournal":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
