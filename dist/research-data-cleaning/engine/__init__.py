"""Core primitives for the local champion lab."""

from .budget import Budget, BudgetExceeded
from .contracts import ContractError, build_result, validate_result
from .evidence import (
    EvidenceJournal,
    atomic_write_bytes,
    atomic_write_json,
    atomic_write_text,
    file_manifest,
    sha256_bytes,
    sha256_file,
)

__all__ = [
    "Budget",
    "BudgetExceeded",
    "ContractError",
    "build_result",
    "validate_result",
    "EvidenceJournal",
    "atomic_write_bytes",
    "atomic_write_json",
    "atomic_write_text",
    "file_manifest",
    "sha256_bytes",
    "sha256_file",
]
