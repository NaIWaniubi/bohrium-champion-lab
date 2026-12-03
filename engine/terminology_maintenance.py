"""Auditable maintenance mode for a bilingual terminology library.

The maintenance workflow consumes an existing CSV table, a JSON change-request
file, and source cards. It never treats a requested change as applied until the
source status is ``confirmed``; every decision retains the source quote and the
revision reason so that the resulting table can be audited later.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import re
import sys
import tempfile
from typing import Any, Iterable, Mapping, Sequence

try:  # Support both ``python -m engine.terminology_maintenance`` and direct CLI use.
    from .contracts import build_result, validate_result
    from .evidence import atomic_write_json
except ImportError:  # pragma: no cover - exercised only by direct script execution.
    from contracts import build_result, validate_result
    from evidence import atomic_write_json


STATUSES = ("missing", "unread", "access_failed", "concept_mismatch", "confirmed")
ISSUE_STATUSES = set(STATUSES) - {"confirmed"}

TERM_FIELDS = (
    "id",
    "en",
    "zh",
    "subdirection",
    "definition",
    "boundary",
    "aliases",
    "evidence_ids",
    "source_id",
    "source",
    "source_quote",
    "quote",
    "locator",
    "status",
    "revision_reason",
)

CSV_FIELDS = (
    "id",
    "en",
    "zh",
    "subdirection",
    "definition",
    "boundary",
    "aliases",
    "evidence_ids",
    "source_id",
    "source",
    "source_quote",
    "quote",
    "locator",
    "status",
    "revision_reason",
    "reason",
    "action",
    "requested_action",
    "applied",
    "change_id",
    "request_id",
    "source_path",
    "status_reason",
    "before",
    "after",
    "proposed",
    "field_changes",
    "merged_into",
)

_FIELD_ALIASES = {
    "term_id": "id",
    "stable_id": "id",
    "术语id": "id",
    "english": "en",
    "english_term": "en",
    "term_en": "en",
    "英文": "en",
    "英文术语": "en",
    "chinese": "zh",
    "chinese_term": "zh",
    "term_zh": "zh",
    "中文": "zh",
    "中文术语": "zh",
    "sub_direction": "subdirection",
    "子方向": "subdirection",
    "usage_boundary": "boundary",
    "使用边界": "boundary",
    "alias": "aliases",
    "别称": "aliases",
    "别名": "aliases",
    "evidence_id": "evidence_ids",
    "来源id": "source_id",
    "来源": "source",
    "来源卡": "source_card",
    "evidence_quote": "source_quote",
    "原文短引文": "source_quote",
    "引文": "source_quote",
    "quote": "source_quote",
    "位置": "locator",
    "收录状态": "original_status",
    "修订原因": "revision_reason",
    "原因": "revision_reason",
}

_ACTION_ALIASES = {
    "add": "add",
    "new": "add",
    "create": "add",
    "新增": "add",
    "modify": "modify",
    "update": "modify",
    "revise": "modify",
    "edit": "modify",
    "修改": "modify",
    "keep": "keep",
    "retain": "keep",
    "保留": "keep",
    "delete": "delete",
    "remove": "delete",
    "删除": "delete",
    "merge": "merge",
    "合并": "merge",
    "verify": "verify",
    "check": "verify",
    "audit": "verify",
    "核对": "verify",
}

_STATUS_ALIASES = {
    "missing": "missing",
    "not_provided": "missing",
    "absent": "missing",
    "未提供": "missing",
    "unread": "unread",
    "not_read": "unread",
    "未读": "unread",
    "access_failed": "access_failed",
    "access_denied": "access_failed",
    "inaccessible": "access_failed",
    "failed": "access_failed",
    "访问失败": "access_failed",
    "concept_mismatch": "concept_mismatch",
    "mismatch": "concept_mismatch",
    "概念不符": "concept_mismatch",
    "概念不对应": "concept_mismatch",
    "confirmed": "confirmed",
    "ok": "confirmed",
    "verified": "confirmed",
    "read": "confirmed",
    "available": "confirmed",
    "已确认": "confirmed",
}


class TerminologyMaintenanceError(ValueError):
    """Raised when an input cannot be interpreted as maintenance data."""


def _snake(value: str) -> str:
    value = value.strip().lower().replace("-", "_").replace(" ", "_")
    return re.sub(r"_+", "_", value)


def _canonical_key(value: str) -> str:
    key = _snake(value)
    return _FIELD_ALIASES.get(key, key)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip()


def _bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    normalized = _text(value).lower()
    if normalized in {"true", "yes", "1", "是", "已读"}:
        return True
    if normalized in {"false", "no", "0", "否", "未读"}:
        return False
    return None


def _status(value: Any) -> str:
    return _STATUS_ALIASES.get(_snake(_text(value)), _snake(_text(value)))


def _dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        item = _text(value)
        if not item:
            continue
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _split_aliases(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return _dedupe(_text(item) for item in value)
    return _dedupe(re.split(r"[;|、，,]+", _text(value)))


def _load_json(path: pathlib.Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise TerminologyMaintenanceError(f"JSON input not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise TerminologyMaintenanceError(f"invalid JSON in {path}: {exc}") from exc


def _read_old_table(path: pathlib.Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise TerminologyMaintenanceError(f"old terminology CSV not found: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise TerminologyMaintenanceError("old terminology CSV has no header")
        for index, raw in enumerate(reader, start=1):
            normalized = {_canonical_key(key): _text(value) for key, value in raw.items() if key is not None}
            rows.append(_normalize_term(normalized, index))
    ids = [row["id"] for row in rows]
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise TerminologyMaintenanceError(f"duplicate term id(s) in old CSV: {', '.join(duplicates)}")
    return rows


def _normalize_term(raw: Mapping[str, Any], index: int = 0) -> dict[str, Any]:
    row = {_canonical_key(str(key)): value for key, value in raw.items()}
    term: dict[str, Any] = {field: _text(row.get(field)) for field in TERM_FIELDS}
    term["id"] = _text(row.get("id")) or f"T{index:03d}"
    term["status"] = _text(row.get("original_status")) or _text(row.get("status")) or "collected"
    term["revision_reason"] = _text(row.get("revision_reason"))
    term["source_quote"] = _text(row.get("source_quote")) or _text(row.get("quote"))
    term["quote"] = term["source_quote"]
    for key, value in row.items():
        if key not in term:
            term[key] = value
    return term


def _load_change_payload(source: str | os.PathLike[str] | Mapping[str, Any] | Sequence[Any]) -> tuple[list[Any], str, pathlib.Path | None]:
    if isinstance(source, Mapping):
        requests = source.get("requests") or source.get("changes") or source.get("change_requests") or []
        if not isinstance(requests, (list, tuple)):
            raise TerminologyMaintenanceError("change-request object must contain a requests array")
        return list(requests), _text(source.get("case_id")), None
    if isinstance(source, (list, tuple)):
        return list(source), "", None
    path = pathlib.Path(source)
    data = _load_json(path)
    if isinstance(data, list):
        return data, "", path.parent
    if not isinstance(data, dict):
        raise TerminologyMaintenanceError("change-request JSON must be an object or array")
    requests = data.get("requests") or data.get("changes") or data.get("change_requests") or []
    if not isinstance(requests, list):
        raise TerminologyMaintenanceError("change-request JSON must contain a requests array")
    return requests, _text(data.get("case_id")), path.parent


def _flatten_request(raw: Mapping[str, Any], index: int, base_dir: pathlib.Path | None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for nested_key in ("term", "proposed", "after", "fields", "values", "changes"):
        nested = raw.get(nested_key)
        if isinstance(nested, Mapping):
            for key, value in nested.items():
                merged.setdefault(_canonical_key(str(key)), value)
    for key, value in raw.items():
        merged[_canonical_key(str(key))] = value

    requested_action = _snake(_text(merged.get("action") or merged.get("operation") or "keep"))
    action = _ACTION_ALIASES.get(requested_action, requested_action)
    if action not in {"add", "modify", "keep", "delete", "merge", "verify"}:
        raise TerminologyMaintenanceError(f"unsupported change action: {requested_action or '(empty)'}")

    payload_fields = {
        field
        for field in TERM_FIELDS
        if field not in {"id", "status", "revision_reason"} and field in merged and merged[field] not in (None, "")
    }
    if action == "verify":
        action = "modify" if payload_fields else "keep"

    request_id = _text(merged.get("request_id") or merged.get("change_id") or merged.get("id")) or f"R{index:03d}"
    term_id = _text(merged.get("term_id") or merged.get("target_id") or merged.get("id"))
    if action == "merge":
        term_id = _text(merged.get("term_id") or merged.get("source_term_id") or merged.get("id"))
    merge_into = _text(merged.get("merge_into") or merged.get("into") or merged.get("canonical_id"))
    if action == "merge" and not merge_into:
        merge_into = _text(merged.get("target_id"))

    source_card = _text(merged.get("source_card"))
    source_card_path = ""
    if source_card and base_dir is not None:
        candidate = pathlib.Path(source_card)
        source_card_path = str(candidate if candidate.is_absolute() else base_dir / candidate)

    reason = _text(merged.get("revision_reason") or merged.get("reason") or merged.get("justification"))
    default_reasons = {
        "add": "Add term requested by the change request.",
        "modify": "Apply the requested terminology revision.",
        "keep": "No change requested; retained unchanged.",
        "delete": "Delete term requested by the change request.",
        "merge": "Merge the duplicate term into the canonical entry.",
    }
    request = dict(merged)
    request.update(
        {
            "request_id": request_id,
            "change_id": request_id,
            "term_id": term_id,
            "action": action,
            "requested_action": requested_action,
            "merge_into": merge_into,
            "source_card": source_card,
            "source_card_path": source_card_path,
            "revision_reason": reason or default_reasons[action],
        }
    )
    return request


def _load_requests(source: str | os.PathLike[str] | Mapping[str, Any] | Sequence[Any]) -> tuple[list[dict[str, Any]], str]:
    payload, case_id, base_dir = _load_change_payload(source)
    requests = []
    for index, raw in enumerate(payload, start=1):
        if not isinstance(raw, Mapping):
            raise TerminologyMaintenanceError(f"change request {index} must be an object")
        requests.append(_flatten_request(raw, index, base_dir))
    return requests, case_id


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        return {}, text
    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split(":", 1)
        metadata[_canonical_key(key)] = value.strip().strip("\"'")
    return metadata, "\n".join(lines[end + 1 :]).strip()


def _extract_field(text: str, names: Sequence[str]) -> str:
    alternatives = "|".join(re.escape(name) for name in names)
    match = re.search(rf"(?im)^\s*(?:{alternatives})\s*[:：]\s*(.+?)\s*$", text)
    return match.group(1).strip().strip("\"'") if match else ""


def _parse_text_card(path: pathlib.Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig")
    metadata, body = _parse_frontmatter(text)
    metadata.setdefault("source_id", _extract_field(body, ("source_id", "source id", "来源ID", "来源 ID")))
    metadata.setdefault("title", _extract_field(body, ("title", "标题")))
    metadata.setdefault("status", _extract_field(body, ("status", "review_status", "状态")))
    metadata.setdefault("read_scope", _extract_field(body, ("read_scope", "read scope", "实际阅读范围", "阅读范围")))
    metadata.setdefault("locator", _extract_field(body, ("locator", "location", "位置")))
    metadata.setdefault("source_quote", _extract_field(body, ("source_quote", "quote", "原文短引文", "短引文", "引文")))
    metadata["text"] = body
    metadata["path"] = str(path)
    return metadata


def _card_objects(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, Mapping)]
    if not isinstance(data, Mapping):
        raise TerminologyMaintenanceError("source-card JSON must contain an object or array")
    for key in ("sources", "source_cards", "cards"):
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, Mapping)]
    if any(key in data for key in ("source_id", "id", "card_id", "quote", "source_quote", "status")):
        return [data]
    cards: list[dict[str, Any]] = []
    for source_id, value in data.items():
        if isinstance(value, Mapping):
            card = dict(value)
            card.setdefault("source_id", source_id)
            cards.append(card)
    if not cards:
        raise TerminologyMaintenanceError("source-card JSON does not contain any source cards")
    return cards


def _normalize_card(raw: Mapping[str, Any], path: pathlib.Path | None = None) -> dict[str, Any]:
    row = {_canonical_key(str(key)): value for key, value in raw.items()}
    source_id = _text(row.get("source_id") or row.get("id") or row.get("card_id") or row.get("name"))
    if not source_id and path is not None:
        source_id = path.stem
    if not source_id:
        raise TerminologyMaintenanceError("source card is missing source_id")

    raw_status = _status(row.get("status") or row.get("review_status") or row.get("access_status"))
    read_value = _bool(row.get("read") if "read" in row else row.get("is_read"))
    read_scope = _text(row.get("read_scope") or row.get("reading_scope") or row.get("scope"))
    quote = _text(row.get("source_quote") or row.get("quote") or row.get("evidence_quote"))
    text = _text(row.get("text") or row.get("content") or row.get("body"))
    if read_value is None:
        if raw_status in ISSUE_STATUSES:
            read_value = False
        else:
            read_value = bool(read_scope or quote or text or raw_status == "confirmed")
    if not raw_status:
        raw_status = "confirmed" if read_value else "unread"
    elif raw_status not in STATUSES:
        raw_status = "confirmed" if read_value else "unread"

    return {
        "source_id": source_id,
        "title": _text(row.get("title")),
        "status": raw_status,
        "read": bool(read_value),
        "read_scope": read_scope,
        "locator": _text(row.get("locator") or row.get("location")),
        "source_quote": quote,
        "quote": quote,
        "text": text,
        "path": _text(row.get("path") or (str(path) if path else "")),
        "concept_match": _bool(row.get("concept_match") or row.get("concept_verified") or row.get("matches_concept")),
        "raw": dict(raw),
    }


def _load_source_cards(
    source: str | os.PathLike[str] | Mapping[str, Any] | Sequence[Any] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    if source is None:
        return {}, []
    paths: list[pathlib.Path] = []
    inline: list[dict[str, Any]] = []
    if isinstance(source, Mapping):
        inline = _card_objects(source)
    elif isinstance(source, (list, tuple)):
        for item in source:
            if isinstance(item, Mapping):
                inline.append(dict(item))
            else:
                paths.append(pathlib.Path(item))
    else:
        root = pathlib.Path(source)
        if root.is_dir():
            paths = sorted(
                path
                for path in root.rglob("*")
                if path.is_file() and path.suffix.lower() in {".json", ".md", ".markdown", ".txt"}
            )
        elif root.is_file():
            paths = [root]
        else:
            raise TerminologyMaintenanceError(f"source cards not found: {root}")

    raw_cards = inline
    for path in paths:
        if path.suffix.lower() == ".json":
            raw_cards.extend(_card_objects(_load_json(path)))
        else:
            raw_cards.append(_parse_text_card(path))

    cards: dict[str, dict[str, Any]] = {}
    for raw in raw_cards:
        card_path = pathlib.Path(raw["path"]) if raw.get("path") else None
        card = _normalize_card(raw, card_path)
        existing = cards.get(card["source_id"])
        if existing is None:
            cards[card["source_id"]] = card
        else:
            for key, value in card.items():
                if key != "raw" and not existing.get(key) and value:
                    existing[key] = value
    return cards, list(cards.values())


def _match_card(
    request: Mapping[str, Any],
    before: Mapping[str, Any] | None,
    cards: Mapping[str, dict[str, Any]],
) -> dict[str, Any] | None:
    candidates = [
        _text(request.get("source_id")),
        _text(request.get("source")),
        _text(request.get("card_id")),
        _text(request.get("evidence_id")),
    ]
    if before:
        candidates.extend([_text(before.get("source_id")), _text(before.get("source"))])
    for candidate in candidates:
        if candidate and candidate in cards:
            return cards[candidate]

    card_ref = _text(request.get("source_card_path") or request.get("source_card"))
    if card_ref:
        normalized = card_ref.replace("\\", "/").lower()
        for card in cards.values():
            card_path = _text(card.get("path")).replace("\\", "/").lower()
            if normalized == card_path or normalized.endswith(card_path) or card_path.endswith(normalized):
                return card
        stem = pathlib.Path(card_ref).stem.casefold()
        for card in cards.values():
            if _text(card.get("source_id")).casefold() == stem:
                return card

    quote = _text(request.get("source_quote"))
    if quote:
        matches = [card for card in cards.values() if quote == _text(card.get("source_quote")) or quote in _text(card.get("text"))]
        if len(matches) == 1:
            return matches[0]
    return None


def _quote_supports_term(quote: str, term: Mapping[str, Any]) -> bool:
    normalized_quote = re.sub(r"\s+", " ", quote).casefold()
    aliases = _split_aliases(term.get("aliases"))
    en = _text(term.get("en"))
    zh = _text(term.get("zh"))
    en_aliases = [alias for alias in aliases if not re.search(r"[\u3400-\u9fff]", alias)]
    zh_aliases = [alias for alias in aliases if re.search(r"[\u3400-\u9fff]", alias)]
    en_ok = not en or any(re.sub(r"\s+", " ", item).casefold() in normalized_quote for item in _dedupe([en, *en_aliases]))
    zh_ok = not zh or any(item in quote for item in _dedupe([zh, *zh_aliases]))
    return en_ok and zh_ok


def _determine_status(
    request: Mapping[str, Any],
    before: Mapping[str, Any] | None,
    proposed: Mapping[str, Any],
    card: Mapping[str, Any] | None,
) -> tuple[str, str, str]:
    explicit = _status(request.get("status") or request.get("review_status"))
    if explicit in ISSUE_STATUSES:
        reasons = {
            "missing": "change request marks the source as missing",
            "unread": "change request marks the source as unread",
            "access_failed": "change request marks source access as failed",
            "concept_mismatch": "change request marks the proposed concept as mismatched",
        }
        return explicit, reasons[explicit], _text(request.get("source_quote"))

    if card is None:
        return "missing", "no matching source card was provided", _text(request.get("source_quote"))

    card_status = _status(card.get("status"))
    if card_status in ISSUE_STATUSES:
        reasons = {
            "missing": "source card marks the source as missing",
            "unread": "source card exists but was not read",
            "access_failed": "source card records an access failure",
            "concept_mismatch": "source card records a concept mismatch",
        }
        return card_status, reasons[card_status], _text(request.get("source_quote") or card.get("source_quote"))

    if card.get("read") is False:
        return "unread", "source card exists but was not read", _text(request.get("source_quote") or card.get("source_quote"))

    quote = _text(
        request.get("source_quote")
        or card.get("source_quote")
        or card.get("text")
        or (before or {}).get("source_quote")
    )
    if not quote:
        return "missing", "no source quote is available", ""

    concept_match = _bool(request.get("concept_match") or request.get("concept_verified") or request.get("matches_concept"))
    if concept_match is None:
        concept_match = _bool(card.get("concept_match"))
    if concept_match is False:
        return "concept_mismatch", "source explicitly does not support the proposed concept", quote
    if concept_match is not True and not _quote_supports_term(quote, proposed):
        return "concept_mismatch", "source quote does not contain the proposed English and Chinese expressions", quote
    return "confirmed", "source quote supports the proposed terminology", quote


def _field_changes(before: Mapping[str, Any] | None, after: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    before = before or {}
    after = after or {}
    changes: dict[str, dict[str, Any]] = {}
    for field in TERM_FIELDS:
        if field in {"id", "status", "revision_reason"}:
            continue
        if before.get(field, "") != after.get(field, ""):
            changes[field] = {"before": before.get(field, ""), "after": after.get(field, "")}
    return changes


def _merge_aliases(target: str, *values: str) -> str:
    return "; ".join(_dedupe([*_split_aliases(target), *(_split_aliases(value) for value in values)]))


def _merge_evidence(target: str, *values: str) -> str:
    items: list[str] = []
    for value in (target, *values):
        items.extend(_split_aliases(value))
    return "; ".join(_dedupe(items))


def _list_item(
    term: Mapping[str, Any] | None,
    *,
    term_id: str,
    action: str,
    requested_action: str,
    status: str,
    status_reason: str,
    applied: bool,
    source_id: str,
    source_path: str,
    source_quote: str,
    locator: str,
    revision_reason: str,
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any] | None,
    proposed: Mapping[str, Any] | None,
    merged_into: str = "",
) -> dict[str, Any]:
    base = dict(after or before or proposed or {})
    base.update(
        {
            "id": term_id,
            "action": action,
            "requested_action": requested_action,
            "status": status,
            "status_reason": status_reason,
            "applied": applied,
            "source_id": source_id,
            "source_path": source_path,
            "source_quote": source_quote,
            "quote": source_quote,
            "locator": locator,
            "revision_reason": revision_reason,
            "reason": revision_reason,
            "before": dict(before) if before is not None else None,
            "after": dict(after) if after is not None else None,
            "proposed": dict(proposed) if proposed is not None else None,
            "field_changes": _field_changes(before, after),
            "merged_into": merged_into,
        }
    )
    return base


def _audit_entry(item: Mapping[str, Any], *, before: Mapping[str, Any] | None, after: Mapping[str, Any] | None, proposed: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        "change_id": _text(item.get("change_id")),
        "request_id": _text(item.get("request_id")),
        "term_id": _text(item.get("id")),
        "action": _text(item.get("action")),
        "requested_action": _text(item.get("requested_action")),
        "status": _text(item.get("status")),
        "status_reason": _text(item.get("status_reason")),
        "applied": bool(item.get("applied")),
        "source_id": _text(item.get("source_id")),
        "source_path": _text(item.get("source_path")),
        "source_quote": _text(item.get("source_quote")),
        "quote": _text(item.get("quote")),
        "locator": _text(item.get("locator")),
        "revision_reason": _text(item.get("revision_reason")),
        "reason": _text(item.get("reason")),
        "before": dict(before) if before is not None else None,
        "after": dict(after) if after is not None else None,
        "proposed": dict(proposed) if proposed is not None else None,
        "field_changes": dict(item.get("field_changes") or {}),
        "merged_into": _text(item.get("merged_into")),
    }


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _write_csv(path: pathlib.Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(fieldnames), extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({field: _csv_value(row.get(field)) for field in fieldnames})
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def _write_summary(path: pathlib.Path, report: Mapping[str, Any]) -> None:
    metrics = report["metrics"]
    lines = [
        "# Terminology maintenance",
        "",
        f"- Status: {report['status']}",
        f"- Added: {metrics['added']}",
        f"- Modified: {metrics['modified']}",
        f"- Retained: {metrics['retained']}",
        f"- Deleted: {metrics['deleted']}",
        f"- Pending: {metrics['pending']}",
        "",
        "## Pending items",
        "",
    ]
    if report["pending"]:
        for item in report["pending"]:
            lines.append(
                f"- {item.get('id', '')} [{item.get('status', '')}] "
                f"{item.get('status_reason', '')} — {item.get('revision_reason', '')}"
            )
    else:
        lines.append("- None")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_outputs(
    output_dir: pathlib.Path,
    report: Mapping[str, Any],
    *,
    old_table: pathlib.Path,
    changes_source: Any,
    cards_source: Any,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, key in (
        ("added.csv", "added"),
        ("modified.csv", "modified"),
        ("retained.csv", "retained"),
        ("deleted.csv", "deleted"),
        ("pending.csv", "pending"),
    ):
        _write_csv(output_dir / name, report[key], CSV_FIELDS)
    _write_csv(output_dir / "terminology.csv", report["terms"], TERM_FIELDS)
    _write_csv(output_dir / "terms.csv", report["terms"], TERM_FIELDS)

    atomic_write_json(output_dir / "terms.json", report["terms"])
    atomic_write_json(output_dir / "pending.json", report["pending"])
    atomic_write_json(output_dir / "sources.json", report["sources"])
    atomic_write_json(output_dir / "evidence.json", report["evidence"])
    atomic_write_json(output_dir / "changes.json", report["changes"])
    atomic_write_json(
        output_dir / "run-log.json",
        {
            "case_id": report["case_id"],
            "status": report["status"],
            "tool": "engine.terminology_maintenance",
            "inputs": {
                "old_table": str(old_table),
                "changes": str(changes_source) if isinstance(changes_source, (str, os.PathLike)) else "inline",
                "source_cards": str(cards_source) if isinstance(cards_source, (str, os.PathLike)) else "inline",
            },
            "metrics": report["metrics"],
            "uncertainty": report["uncertainty"],
        },
    )
    _write_summary(output_dir / "summary.md", report)
    atomic_write_json(output_dir / "maintenance_report.json", report)
    atomic_write_json(output_dir / "result.json", report)


def maintain_terminology(
    old_table: str | os.PathLike[str],
    change_requests: str | os.PathLike[str] | Mapping[str, Any] | Sequence[Any],
    source_cards: str | os.PathLike[str] | Mapping[str, Any] | Sequence[Any] | None,
    output_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Return an audited maintenance report and optionally write it to disk.

    ``old_table`` is a CSV with stable term IDs. ``change_requests`` is a JSON
    path (or an already-loaded object/array). ``source_cards`` may be a card
    file, a directory of cards, or an already-loaded card object/array.
    """

    old_path = pathlib.Path(old_table)
    old_rows = _read_old_table(old_path)
    requests, case_id = _load_requests(change_requests)
    cards, card_order = _load_source_cards(source_cards)
    case_id = case_id or old_path.stem

    terms: dict[str, dict[str, Any]] = {row["id"]: dict(row) for row in old_rows}
    original_order = [row["id"] for row in old_rows]
    touched_ids: set[str] = set()
    added: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []
    deleted: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    next_id = 1

    for request in requests:
        action = request["action"]
        requested_action = request["requested_action"]
        term_id = _text(request.get("term_id"))
        if action == "add" and not term_id:
            while f"T{next_id:03d}" in terms:
                next_id += 1
            term_id = f"T{next_id:03d}"
            next_id += 1
        if not term_id:
            quote = _text(request.get("source_quote"))
            item = _list_item(
                None,
                term_id="",
                action=action,
                requested_action=requested_action,
                status="missing",
                status_reason="change request has no target term id",
                applied=False,
                source_id=_text(request.get("source_id")),
                source_path="",
                source_quote=quote,
                locator=_text(request.get("locator")),
                revision_reason=request["revision_reason"],
                before=None,
                after=None,
                proposed=None,
            )
            item["change_id"] = request["change_id"]
            item["request_id"] = request["request_id"]
            pending.append(item)
            audit.append(_audit_entry(item, before=None, after=None, proposed=None))
            continue

        touched_ids.add(term_id)
        before = terms.get(term_id)
        if action == "merge":
            merge_into = _text(request.get("merge_into"))
            touched_ids.add(merge_into)
            target_before = terms.get(merge_into)
            card = _match_card(request, before, cards)
            if before is None or target_before is None or not merge_into:
                status = "missing"
                status_reason = "merge source or canonical target term was not found"
                quote = _text(request.get("source_quote") or (card or {}).get("source_quote"))
                source_item = _list_item(
                    before,
                    term_id=term_id,
                    action=action,
                    requested_action=requested_action,
                    status=status,
                    status_reason=status_reason,
                    applied=False,
                    source_id=_text(request.get("source_id") or (before or {}).get("source_id")),
                    source_path=_text((card or {}).get("path")),
                    source_quote=quote,
                    locator=_text(request.get("locator") or (card or {}).get("locator")),
                    revision_reason=request["revision_reason"],
                    before=before,
                    after=before,
                    proposed=before,
                    merged_into=merge_into,
                )
                source_item["change_id"] = request["change_id"]
                source_item["request_id"] = request["request_id"]
                deleted.append(source_item)
                pending.append(source_item)
                audit.append(_audit_entry(source_item, before=before, after=before, proposed=before))
                continue

            status, status_reason, quote = _determine_status(request, before, before, card)
            proposed_target = dict(target_before)
            proposed_target["aliases"] = _merge_aliases(
                target_before.get("aliases", ""),
                before.get("en", ""),
                before.get("zh", ""),
                before.get("aliases", ""),
            )
            proposed_target["evidence_ids"] = _merge_evidence(
                target_before.get("evidence_ids", ""),
                before.get("evidence_ids", ""),
                request.get("source_id", ""),
                before.get("source_id", ""),
            )
            applied = status == "confirmed"
            target_after = proposed_target if applied else target_before
            if applied:
                terms[merge_into] = dict(proposed_target)
                del terms[term_id]

            target_item = _list_item(
                proposed_target,
                term_id=merge_into,
                action=action,
                requested_action=requested_action,
                status=status,
                status_reason=status_reason,
                applied=applied,
                source_id=_text(request.get("source_id") or (card or {}).get("source_id")),
                source_path=_text((card or {}).get("path")),
                source_quote=quote,
                locator=_text(request.get("locator") or (card or {}).get("locator")),
                revision_reason=request["revision_reason"],
                before=target_before,
                after=target_after,
                proposed=proposed_target,
                merged_into=merge_into,
            )
            target_item["change_id"] = request["change_id"]
            target_item["request_id"] = request["request_id"]
            modified.append(target_item)

            source_item = _list_item(
                before,
                term_id=term_id,
                action=action,
                requested_action=requested_action,
                status=status,
                status_reason=status_reason,
                applied=applied,
                source_id=_text(request.get("source_id") or (card or {}).get("source_id")),
                source_path=_text((card or {}).get("path")),
                source_quote=quote,
                locator=_text(request.get("locator") or (card or {}).get("locator")),
                revision_reason=request["revision_reason"],
                before=before,
                after=None if applied else before,
                proposed=None,
                merged_into=merge_into,
            )
            source_item["change_id"] = request["change_id"]
            source_item["request_id"] = request["request_id"]
            deleted.append(source_item)
            if not applied:
                pending.append(source_item)
            merge_audit = _audit_entry(source_item, before=before, after=None if applied else before, proposed=None)
            merge_audit["target_term_id"] = merge_into
            merge_audit["target_before"] = dict(target_before)
            merge_audit["target_after"] = dict(target_after) if target_after is not None else None
            audit.append(merge_audit)
            continue

        card = _match_card(request, before, cards)
        if action == "add":
            proposed = {field: _text(request.get(field)) for field in TERM_FIELDS if field not in {"id", "status", "revision_reason"}}
            proposed["id"] = term_id
            proposed["status"] = "collected"
            if term_id in terms:
                status, status_reason, quote = "concept_mismatch", "term id already exists in the terminology table", _text(request.get("source_quote"))
                applied = False
            else:
                status, status_reason, quote = _determine_status(request, None, proposed, card)
                applied = status == "confirmed"
            if applied:
                proposed["source_id"] = _text(request.get("source_id") or (card or {}).get("source_id"))
                proposed["source"] = _text(request.get("source") or proposed["source_id"])
                proposed["source_quote"] = quote
                proposed["quote"] = quote
                proposed["locator"] = _text(request.get("locator") or (card or {}).get("locator"))
                proposed["evidence_ids"] = _merge_evidence(request.get("evidence_ids", ""), proposed["source_id"])
                proposed["status"] = "confirmed"
                proposed["revision_reason"] = request["revision_reason"]
                terms[term_id] = dict(proposed)
            item = _list_item(
                proposed,
                term_id=term_id,
                action=action,
                requested_action=requested_action,
                status=status,
                status_reason=status_reason,
                applied=applied,
                source_id=_text(request.get("source_id") or (card or {}).get("source_id")),
                source_path=_text((card or {}).get("path")),
                source_quote=quote,
                locator=_text(request.get("locator") or (card or {}).get("locator")),
                revision_reason=request["revision_reason"],
                before=None,
                after=terms.get(term_id) if applied else None,
                proposed=proposed,
            )
            item["change_id"] = request["change_id"]
            item["request_id"] = request["request_id"]
            added.append(item)
            if not applied:
                pending.append(item)
            audit.append(_audit_entry(item, before=None, after=terms.get(term_id) if applied else None, proposed=proposed))
            continue

        if before is None:
            status, status_reason, quote = "missing", "target term was not found in the old table", _text(request.get("source_quote") or (card or {}).get("source_quote"))
            proposed = None
            applied = False
            after = None
        else:
            proposed = dict(before)
            for field in TERM_FIELDS:
                if field in {"id", "status", "revision_reason"}:
                    continue
                if field in request and request[field] not in (None, ""):
                    proposed[field] = _text(request[field])
            if action == "delete":
                proposed = dict(before)
            status, status_reason, quote = _determine_status(request, before, proposed, card)
            applied = status == "confirmed"
            after = proposed if applied and action == "modify" else before
            if action == "delete":
                after = None if applied else before
            if applied and action == "modify":
                proposed["source_id"] = _text(request.get("source_id") or (card or {}).get("source_id") or before.get("source_id"))
                proposed["source"] = _text(request.get("source") or proposed["source_id"] or before.get("source"))
                proposed["source_quote"] = quote
                proposed["quote"] = quote
                proposed["locator"] = _text(request.get("locator") or (card or {}).get("locator") or before.get("locator"))
                proposed["evidence_ids"] = _merge_evidence(before.get("evidence_ids", ""), request.get("evidence_ids", ""), proposed["source_id"])
                proposed["status"] = "confirmed"
                proposed["revision_reason"] = request["revision_reason"]
                terms[term_id] = dict(proposed)
                after = dict(proposed)
            elif applied and action == "delete":
                del terms[term_id]

        item = _list_item(
            proposed or before,
            term_id=term_id,
            action=action,
            requested_action=requested_action,
            status=status,
            status_reason=status_reason,
            applied=applied,
            source_id=_text(request.get("source_id") or (card or {}).get("source_id") or (before or {}).get("source_id")),
            source_path=_text((card or {}).get("path")),
            source_quote=quote,
            locator=_text(request.get("locator") or (card or {}).get("locator") or (before or {}).get("locator")),
            revision_reason=request["revision_reason"],
            before=before,
            after=after,
            proposed=proposed,
        )
        item["change_id"] = request["change_id"]
        item["request_id"] = request["request_id"]
        if action == "delete":
            deleted.append(item)
        elif action == "modify":
            modified.append(item)
        else:
            retained.append(item)
        if not applied:
            pending.append(item)
        audit.append(_audit_entry(item, before=before, after=after, proposed=proposed))

    for term_id in original_order:
        if term_id in touched_ids or term_id not in terms:
            continue
        before = terms[term_id]
        request = {
            "action": "keep",
            "requested_action": "keep",
            "request_id": f"KEEP-{term_id}",
            "change_id": f"KEEP-{term_id}",
            "term_id": term_id,
            "source_id": before.get("source_id", ""),
            "source": before.get("source", ""),
            "source_quote": before.get("source_quote", ""),
            "locator": before.get("locator", ""),
            "revision_reason": "No change requested; retained unchanged.",
        }
        card = _match_card(request, before, cards)
        status, status_reason, quote = _determine_status(request, before, before, card)
        item = _list_item(
            before,
            term_id=term_id,
            action="keep",
            requested_action="keep",
            status=status,
            status_reason=status_reason,
            applied=True,
            source_id=_text(request.get("source_id") or (card or {}).get("source_id")),
            source_path=_text((card or {}).get("path")),
            source_quote=quote,
            locator=_text(request.get("locator") or (card or {}).get("locator")),
            revision_reason=request["revision_reason"],
            before=before,
            after=before,
            proposed=before,
        )
        item["change_id"] = request["change_id"]
        item["request_id"] = request["request_id"]
        retained.append(item)
        audit.append(_audit_entry(item, before=before, after=before, proposed=before))
        if status in ISSUE_STATUSES:
            pending.append(item)

    status_counts = {status: sum(1 for entry in audit if entry["status"] == status) for status in STATUSES}
    metrics = {
        "old_terms": len(old_rows),
        "requests": len(requests),
        "added": len(added),
        "modified": len(modified),
        "retained": len(retained),
        "deleted": len(deleted),
        "pending": len(pending),
        "active_terms": len(terms),
        "terms": len(terms),
        **status_counts,
    }
    uncertainty = [f"{item.get('id', '')}: {item.get('status', '')}: {item.get('status_reason', '')}" for item in pending]
    if not requests:
        uncertainty.append("no change requests provided")
    overall_status = "partial" if uncertainty or not requests else "success"

    evidence = [
        {
            "path": _text(item.get("source_path") or item.get("source_id")),
            "quote": _text(item.get("source_quote")),
            "locator": _text(item.get("locator")),
            "term_id": _text(item.get("id")),
            "status": _text(item.get("status")),
        }
        for item in audit
        if _text(item.get("source_quote"))
    ]
    outputs = {
        "maintenance_report": "maintenance_report.json",
        "added_csv": "added.csv",
        "modified_csv": "modified.csv",
        "retained_csv": "retained.csv",
        "deleted_csv": "deleted.csv",
        "pending_csv": "pending.csv",
        "terms_json": "terms.json",
        "pending_json": "pending.json",
        "sources_json": "sources.json",
        "evidence_json": "evidence.json",
        "changes_json": "changes.json",
        "run_log_json": "run-log.json",
        "summary_md": "summary.md",
        "terminology_csv": "terminology.csv",
    }
    report = build_result(
        case_id=case_id,
        status=overall_status,
        outputs=outputs,
        evidence=evidence,
        uncertainty=uncertainty,
        changes=audit,
        metrics=metrics,
    )
    report.update(
        {
            "added": added,
            "modified": modified,
            "retained": retained,
            "deleted": deleted,
            "pending": pending,
            "terms": list(terms.values()),
            "sources": card_order,
        }
    )
    validate_result(report, required_outputs=tuple(outputs))
    if output_dir is not None:
        _write_outputs(pathlib.Path(output_dir), report, old_table=old_path, changes_source=change_requests, cards_source=source_cards)
    return report


process_maintenance = maintain_terminology
run_maintenance = maintain_terminology
maintain = maintain_terminology


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Maintain a bilingual terminology library with source audits.")
    parser.add_argument("--old-table", "--old-csv", required=True, help="Existing terminology CSV")
    parser.add_argument("--changes", "--change-requests", required=True, help="Change-request JSON")
    parser.add_argument("--source-cards", "--source-card-dir", required=True, help="Source-card file or directory")
    parser.add_argument("--output-dir", required=True, help="Directory for maintenance outputs")
    args = parser.parse_args(argv)
    try:
        report = maintain_terminology(args.old_table, args.changes, args.source_cards, args.output_dir)
    except (TerminologyMaintenanceError, OSError) as exc:
        print(f"terminology maintenance failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": report["case_id"], "status": report["status"], "metrics": report["metrics"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
