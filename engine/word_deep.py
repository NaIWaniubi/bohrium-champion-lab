"""Deep DOCX target extraction built on python-docx and WordprocessingML.

The extractor keeps paragraph-level targets (matching the existing fidelity
workflow) while exposing run-level detail.  Indices are zero-based.  A run index
counts every ``w:r`` whose nearest paragraph is the target paragraph, including
runs inside tracked insertions/deletions and hyperlinks.

``original`` is the final/visible paragraph text: insertions are included and
deletions are omitted.  ``all_revision_text`` and ``original_view_text`` are also
returned so no tracked-change content is lost.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from collections import OrderedDict
from typing import Any, Iterable, Sequence

from docx import Document
from docx.oxml.ns import qn


TARGET_ID_RE = re.compile(r"\bE\d{2}\b")

_RUN_REVISION_TYPES = {
    "ins": "insertion",
    "del": "deletion",
    "moveFrom": "move_from",
    "moveTo": "move_to",
}
_PROPERTY_REVISION_TYPES = {
    "rPrChange": "run_property_change",
    "pPrChange": "paragraph_property_change",
    "tblPrChange": "table_property_change",
    "trPrChange": "row_property_change",
    "tcPrChange": "cell_property_change",
    "sectPrChange": "section_property_change",
}
_DELETED_REVISIONS = {"deletion", "move_from"}
_INSERTED_REVISIONS = {"insertion", "move_to"}


class WordDeepError(RuntimeError):
    """Raised when a DOCX cannot be opened or deeply parsed."""


def _local_name(element: Any) -> str:
    tag = getattr(element, "tag", "")
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _node_key(element: Any) -> str:
    """Return a stable key for an lxml node across proxy re-creations."""

    return element.getroottree().getpath(element)


def _nearest_ancestor(element: Any, tag: str) -> Any | None:
    parent = element.getparent()
    while parent is not None:
        if parent.tag == tag:
            return parent
        parent = parent.getparent()
    return None


def _ancestors_until(element: Any, stop: Any) -> Iterable[Any]:
    parent = element.getparent()
    while parent is not None and parent is not stop:
        yield parent
        parent = parent.getparent()


def _normalise_comment_id(value: Any) -> int | str | None:
    if value is None:
        return None
    text = str(value)
    try:
        return int(text)
    except ValueError:
        return text


def _child_value(element: Any, tag: str) -> str | None:
    child = element.find(qn(tag)) if element is not None else None
    return child.get(qn("w:val")) if child is not None else None


def _revision_descriptor(element: Any) -> dict[str, Any]:
    kind = _local_name(element)
    return {
        "kind": kind,
        "type": _RUN_REVISION_TYPES.get(kind) or _PROPERTY_REVISION_TYPES.get(kind, kind),
        "id": element.get(qn("w:id")),
        "author": element.get(qn("w:author")),
        "date": element.get(qn("w:date")),
    }


def _run_text(run: Any) -> str:
    parts: list[str] = []

    def collect(node: Any) -> None:
        if node.tag == qn("w:txbxContent"):
            return
        if node.tag == qn("w:t") or node.tag == qn("w:delText"):
            parts.append(node.text or "")
        elif node.tag == qn("w:tab"):
            parts.append("\t")
        elif node.tag == qn("w:br") or node.tag == qn("w:cr"):
            parts.append("\n")
        elif node.tag == qn("w:noBreakHyphen"):
            parts.append("-")
        elif node.tag == qn("w:softHyphen"):
            parts.append("\u00ad")
        for child in node:
            collect(child)

    collect(run)
    return "".join(parts)


def _highlight_color(run: Any) -> str | None:
    r_pr = run.find(qn("w:rPr"))
    highlight = r_pr.find(qn("w:highlight")) if r_pr is not None else None
    return highlight.get(qn("w:val")) if highlight is not None else None


def _text_box_shape(text_box: Any) -> dict[str, Any]:
    shape: dict[str, Any] = {}
    for ancestor in _ancestors_until(text_box, text_box.getroottree().getroot()):
        name = _local_name(ancestor)
        if name == "docPr":
            shape.update(
                {
                    "shape_id": ancestor.get("id"),
                    "shape_name": ancestor.get("name"),
                    "description": ancestor.get("descr"),
                }
            )
            break
        if name == "shape":
            shape.update(
                {
                    "shape_id": ancestor.get("id"),
                    "shape_name": ancestor.get("title"),
                    "style": ancestor.get("style"),
                }
            )
            break
    return shape


def _format_list_number(value: int, number_format: str | None) -> str:
    if number_format in {None, "none", "bullet"}:
        return ""
    if number_format == "decimal":
        return str(value)
    if number_format in {"upperLetter", "lowerLetter"}:
        letters = ""
        current = max(1, value)
        while current:
            current, remainder = divmod(current - 1, 26)
            letters = chr(65 + remainder) + letters
        return letters if number_format == "upperLetter" else letters.lower()
    if number_format in {"upperRoman", "lowerRoman"}:
        roman = _to_roman(max(1, value))
        return roman if number_format == "upperRoman" else roman.lower()
    return str(value)


def _to_roman(value: int) -> str:
    values = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    parts: list[str] = []
    for amount, symbol in values:
        while value >= amount:
            parts.append(symbol)
            value -= amount
    return "".join(parts)


class _DeepExtractor:
    def __init__(self, document: Any):
        self.document = document
        self.rows: list[dict[str, Any]] = []
        self.comments: dict[int | str, dict[str, Any]] = {}
        self.run_comments: dict[str, set[int | str]] = {}
        self.paragraph_comments: dict[str, set[int | str]] = {}
        self.abstract_levels: dict[str, dict[int, Any]] = {}
        self.numbering: dict[str, dict[str, Any]] = {}
        self.styles: dict[str, Any] = {}
        self.list_counters: dict[int, dict[int, int]] = {}
        self.global_paragraph_index = 0
        self.global_table_index = 0
        self.global_text_box_index = 0
        self.body_paragraph_index = 0
        self.seen_text_boxes: set[str] = set()

    def extract(self) -> list[dict[str, Any]]:
        self._load_comments()
        self._index_comment_anchors()
        self._load_numbering()
        body = self.document.element.body
        self._walk_block_items(body, {"kind": "body", "table_path": (), "text_box_path": ()})

        # Malformed or unusual documents can place a text box outside a paragraph.
        # Process any such box once, after the normal document-order walk.
        for text_box in body.iter(qn("w:txbxContent")):
            if _node_key(text_box) in self.seen_text_boxes:
                continue
            if _nearest_ancestor(text_box, qn("w:txbxContent")) is not None:
                continue
            self.seen_text_boxes.add(_node_key(text_box))
            self._walk_text_box(text_box, {"kind": "body", "table_path": (), "text_box_path": ()})
        unique: list[dict[str, Any]] = []
        seen_rows: set[tuple[Any, ...]] = set()
        for row in self.rows:
            shape = (row.get("text_box") or {}).get("shape") or {}
            key = (row.get("id"), row.get("original"), shape.get("shape_id"))
            if key in seen_rows:
                continue
            seen_rows.add(key)
            unique.append(row)
        return unique

    def _load_comments(self) -> None:
        try:
            comments = self.document.comments
        except (AttributeError, NotImplementedError):
            comments = ()
        for comment in comments:
            comment_id = _normalise_comment_id(comment.comment_id)
            if comment_id is None:
                continue
            timestamp = getattr(comment, "timestamp", None)
            self.comments[comment_id] = {
                "id": comment_id,
                "comment_id": comment_id,
                "author": getattr(comment, "author", "") or "",
                "initials": getattr(comment, "initials", "") or "",
                "date": timestamp.isoformat() if timestamp is not None else None,
                "text": getattr(comment, "text", "") or "",
            }

    def _index_comment_anchors(self) -> None:
        body = self.document.element.body

        def walk(element: Any, active: set[int | str], current_paragraph: Any | None) -> None:
            if element.tag == qn("w:p"):
                parent_paragraph = current_paragraph
                current_paragraph = element
                self.paragraph_comments.setdefault(element, set()).update(active)
            elif element.tag == qn("w:commentRangeStart"):
                comment_id = _normalise_comment_id(element.get(qn("w:id")))
                if comment_id is not None:
                    active.add(comment_id)
                    if current_paragraph is not None:
                        self.paragraph_comments.setdefault(current_paragraph, set()).add(comment_id)
            elif element.tag == qn("w:commentRangeEnd"):
                comment_id = _normalise_comment_id(element.get(qn("w:id")))
                if comment_id is not None:
                    active.discard(comment_id)
            elif element.tag == qn("w:r") and active:
                self.run_comments.setdefault(element, set()).update(active)

            for child in element:
                walk(child, active, current_paragraph)

            if element.tag == qn("w:p"):
                current_paragraph = parent_paragraph

        walk(body, set(), None)

    def _load_numbering(self) -> None:
        try:
            root = self.document.part.numbering_part.element
        except (AttributeError, KeyError, NotImplementedError):
            root = None
        if root is not None:
            for abstract in root.findall(qn("w:abstractNum")):
                abstract_id = abstract.get(qn("w:abstractNumId"))
                if abstract_id is None:
                    continue
                levels: dict[int, Any] = {}
                for level in abstract.findall(qn("w:lvl")):
                    try:
                        index = int(level.get(qn("w:ilvl"), "0"))
                    except ValueError:
                        continue
                    levels[index] = level
                self.abstract_levels[abstract_id] = levels
            for number in root.findall(qn("w:num")):
                num_id = number.get(qn("w:numId"))
                if num_id is None:
                    continue
                abstract_id = _child_value(number, "w:abstractNumId")
                overrides: dict[int, Any] = {}
                for override in number.findall(qn("w:lvlOverride")):
                    try:
                        index = int(override.get(qn("w:ilvl"), "0"))
                    except ValueError:
                        continue
                    overrides[index] = override
                self.numbering[num_id] = {"abstract_id": abstract_id, "overrides": overrides}

        try:
            self.styles = {style.style_id: style.element for style in self.document.styles}
        except (AttributeError, KeyError, NotImplementedError):
            self.styles = {}

    def _walk_block_items(self, container: Any, context: dict[str, Any]) -> None:
        local_paragraph_index = 0
        for child in container:
            if child.tag == qn("w:p"):
                self._process_paragraph(child, context, local_paragraph_index)
                local_paragraph_index += 1
            elif child.tag == qn("w:tbl"):
                self._walk_table(child, context)

    def _walk_table(self, table: Any, context: dict[str, Any]) -> None:
        table_index = self.global_table_index
        self.global_table_index += 1
        for row_index, row in enumerate(table.findall(qn("w:tr"))):
            for cell_index, cell in enumerate(row.findall(qn("w:tc"))):
                position = {"table_index": table_index, "row_index": row_index, "cell_index": cell_index}
                cell_context = {
                    "kind": "table",
                    "table_path": context["table_path"] + (position,),
                    "text_box_path": context["text_box_path"],
                }
                self._walk_block_items(cell, cell_context)

    def _walk_text_box(self, text_box: Any, context: dict[str, Any]) -> None:
        text_box_index = self.global_text_box_index
        self.global_text_box_index += 1
        position = {"text_box_index": text_box_index, "shape": _text_box_shape(text_box)}
        text_box_context = {
            "kind": "text_box",
            "table_path": context["table_path"],
            "text_box_path": context["text_box_path"] + (position,),
        }
        self._walk_block_items(text_box, text_box_context)

    def _process_paragraph(self, paragraph: Any, context: dict[str, Any], local_paragraph_index: int) -> None:
        paragraph_index = self.global_paragraph_index
        self.global_paragraph_index += 1
        body_paragraph_index = None
        if context["kind"] == "body":
            body_paragraph_index = self.body_paragraph_index
            self.body_paragraph_index += 1

        runs = [run for run in paragraph.iter(qn("w:r")) if _nearest_ancestor(run, qn("w:p")) is paragraph]
        run_records: list[dict[str, Any]] = []
        for run_index, run in enumerate(runs):
            revisions = [
                _revision_descriptor(ancestor)
                for ancestor in _ancestors_until(run, paragraph)
                if _local_name(ancestor) in _RUN_REVISION_TYPES
            ]
            revision_types = {revision["type"] for revision in revisions}
            color = _highlight_color(run)
            comment_ids = sorted(self.run_comments.get(run, set()), key=str)
            run_records.append(
                {
                    "run_index": run_index,
                    "text": _run_text(run),
                    "highlighted": bool(color and color.lower() == "yellow"),
                    "highlight_color": color,
                    "revisions": revisions,
                    "comment_ids": comment_ids,
                    "included_in_final": not bool(revision_types & _DELETED_REVISIONS),
                    "included_in_original": not bool(revision_types & _INSERTED_REVISIONS),
                }
            )

        all_text = "".join(record["text"] for record in run_records)
        final_text = "".join(record["text"] for record in run_records if record["included_in_final"])
        original_view_text = "".join(record["text"] for record in run_records if record["included_in_original"])
        yellow_indices = [record["run_index"] for record in run_records if record["highlighted"]]
        revision_indices = [record["run_index"] for record in run_records if record["revisions"]]
        comment_indices = [record["run_index"] for record in run_records if record["comment_ids"]]
        nonempty_indices = [record["run_index"] for record in run_records if record["text"]]

        paragraph_revisions: list[dict[str, Any]] = []
        for element in paragraph.iter():
            if element is paragraph or _nearest_ancestor(element, qn("w:p")) is not paragraph:
                continue
            if _local_name(element) in _PROPERTY_REVISION_TYPES:
                paragraph_revisions.append(_revision_descriptor(element))

        revisions = self._aggregate_revisions(run_records, paragraph_revisions)
        comments = self._aggregate_comments(paragraph, run_records)
        numbering = self._paragraph_numbering(paragraph)
        target_ids = list(dict.fromkeys(TARGET_ID_RE.findall(all_text)))
        in_table = bool(context["table_path"])
        in_text_box = bool(context["text_box_path"])
        is_target = bool(
            target_ids
            or yellow_indices
            or revisions
            or comments
            or numbering
            or in_table
            or in_text_box
        )
        if not is_target or (not all_text.strip() and not target_ids and not revisions and not comments):
            self._process_nested_text_boxes(paragraph, context)
            return

        table_position = self._table_position(context, local_paragraph_index)
        text_box_position = self._text_box_position(context, local_paragraph_index)
        generated_id = self._generated_id(context, body_paragraph_index, local_paragraph_index)
        target_run_indices = sorted(
            set(yellow_indices + revision_indices + comment_indices + nonempty_indices[:1]),
            key=int,
        )
        if not target_run_indices:
            target_run_indices = nonempty_indices[:1]

        for target_id in target_ids or [generated_id]:
            matching_run = next(
                (record["run_index"] for record in run_records if target_id in record["text"]),
                None,
            )
            run_index = matching_run if matching_run is not None else (target_run_indices[0] if target_run_indices else None)
            self.rows.append(
                {
                    "id": target_id,
                    "target_id": target_id,
                    "target_ids": target_ids or [generated_id],
                    "original": final_text.strip(),
                    "text": final_text.strip(),
                    "final_text": final_text.strip(),
                    "original_view_text": original_view_text.strip(),
                    "all_revision_text": all_text.strip(),
                    "paragraph_index": paragraph_index,
                    "document_paragraph_index": paragraph_index,
                    "local_paragraph_index": local_paragraph_index,
                    "body_paragraph_index": body_paragraph_index,
                    "run_index": run_index,
                    "target_run_indices": target_run_indices,
                    "highlighted": bool(yellow_indices),
                    "highlight": {"yellow": bool(yellow_indices), "run_indices": yellow_indices},
                    "highlighted_run_indices": yellow_indices,
                    "has_revisions": bool(revisions),
                    "revisions": revisions,
                    "has_comments": bool(comments),
                    "comments": comments,
                    "numbered": numbering is not None,
                    "numbering": numbering,
                    "table": table_position,
                    "text_box": text_box_position,
                    "location": {
                        "type": context["kind"],
                        "paragraph_index": local_paragraph_index,
                        "document_paragraph_index": paragraph_index,
                        "table": table_position,
                        "text_box": text_box_position,
                    },
                    "runs": run_records,
                }
            )

        self._process_nested_text_boxes(paragraph, context)

    def _process_nested_text_boxes(self, paragraph: Any, context: dict[str, Any]) -> None:
        for text_box in paragraph.iter(qn("w:txbxContent")):
            if _node_key(text_box) in self.seen_text_boxes:
                continue
            if _nearest_ancestor(text_box, qn("w:txbxContent")) is not None:
                continue
            self.seen_text_boxes.add(text_box)
            self._walk_text_box(text_box, context)

    @staticmethod
    def _aggregate_revisions(
        run_records: list[dict[str, Any]], paragraph_revisions: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        aggregated: "OrderedDict[tuple[Any, ...], dict[str, Any]]" = OrderedDict()
        for record in run_records:
            for revision in record["revisions"]:
                key = (revision["kind"], revision["id"], revision["author"], revision["date"])
                if key not in aggregated:
                    aggregated[key] = {**revision, "run_indices": [], "text": ""}
                aggregated[key]["run_indices"].append(record["run_index"])
                aggregated[key]["text"] += record["text"]
        for revision in paragraph_revisions:
            key = (revision["kind"], revision["id"], revision["author"], revision["date"])
            if key not in aggregated:
                aggregated[key] = {**revision, "run_indices": [], "text": ""}
        return list(aggregated.values())

    def _aggregate_comments(self, paragraph: Any, run_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        comment_ids = set(self.paragraph_comments.get(paragraph, set()))
        for record in run_records:
            comment_ids.update(record["comment_ids"])
        comments: list[dict[str, Any]] = []
        for comment_id in sorted(comment_ids, key=str):
            metadata = dict(self.comments.get(comment_id, {"id": comment_id, "comment_id": comment_id, "text": ""}))
            metadata["run_indices"] = [
                record["run_index"] for record in run_records if comment_id in record["comment_ids"]
            ]
            comments.append(metadata)
        return comments

    def _paragraph_numbering(self, paragraph: Any) -> dict[str, Any] | None:
        num_pr = self._find_num_pr(paragraph)
        if num_pr is None:
            return None
        num_id = _child_value(num_pr, "w:numId")
        level_text = _child_value(num_pr, "w:ilvl") or "0"
        if num_id is None:
            return None
        try:
            num_id_int = int(num_id)
            level = int(level_text)
        except ValueError:
            return {"num_id": num_id, "level": level_text, "format": None, "pattern": None, "start": None, "label": None}
        if num_id_int == 0:
            return None

        number = self.numbering.get(num_id, {})
        abstract_id = number.get("abstract_id")
        levels = self.abstract_levels.get(abstract_id, {})
        definitions: list[dict[str, Any]] = []
        for index in range(level + 1):
            override = number.get("overrides", {}).get(index)
            lvl = override.find(qn("w:lvl")) if override is not None else None
            if lvl is None:
                lvl = levels.get(index)
            start_value = _child_value(lvl, "w:start") or "1"
            if override is not None:
                start_value = _child_value(override, "w:startOverride") or start_value
            try:
                start = int(start_value)
            except ValueError:
                start = 1
            definitions.append(
                {
                    "format": _child_value(lvl, "w:numFmt"),
                    "pattern": _child_value(lvl, "w:lvlText") or "",
                    "start": start,
                }
            )

        counters = self.list_counters.setdefault(num_id_int, {})
        if level in counters:
            counters[level] += 1
        else:
            counters[level] = definitions[level]["start"]
        for deeper in list(counters):
            if deeper > level:
                del counters[deeper]
        for index in range(level):
            counters.setdefault(index, definitions[index]["start"])

        replacements = {
            str(index + 1): _format_list_number(counters[index], definitions[index]["format"])
            for index in range(level + 1)
        }
        label = re.sub(r"%([1-9])", lambda match: replacements.get(match.group(1), match.group(0)), definitions[level]["pattern"])
        return {
            "num_id": num_id_int,
            "abstract_num_id": abstract_id,
            "level": level,
            "format": definitions[level]["format"],
            "pattern": definitions[level]["pattern"],
            "start": definitions[level]["start"],
            "label": label,
        }

    def _find_num_pr(self, paragraph: Any) -> Any | None:
        p_pr = paragraph.find(qn("w:pPr"))
        if p_pr is not None:
            num_pr = p_pr.find(qn("w:numPr"))
            if num_pr is not None:
                return num_pr
            style_id = _child_value(p_pr, "w:pStyle")
        else:
            style_id = None

        visited: set[str] = set()
        while style_id and style_id not in visited:
            visited.add(style_id)
            style = self.styles.get(style_id)
            if style is None:
                break
            style_p_pr = style.find(qn("w:pPr"))
            if style_p_pr is not None:
                num_pr = style_p_pr.find(qn("w:numPr"))
                if num_pr is not None:
                    return num_pr
            style_id = _child_value(style, "w:basedOn")
        return None

    @staticmethod
    def _table_position(context: dict[str, Any], local_paragraph_index: int) -> dict[str, Any] | None:
        if not context["table_path"]:
            return None
        position = dict(context["table_path"][-1])
        position["paragraph_index"] = local_paragraph_index if context["kind"] == "table" else None
        position["depth"] = len(context["table_path"])
        position["path"] = [dict(item) for item in context["table_path"]]
        return position

    @staticmethod
    def _text_box_position(context: dict[str, Any], local_paragraph_index: int) -> dict[str, Any] | None:
        if not context["text_box_path"]:
            return None
        position = dict(context["text_box_path"][-1])
        position["paragraph_index"] = local_paragraph_index if context["kind"] == "text_box" else None
        position["depth"] = len(context["text_box_path"])
        position["path"] = [dict(item) for item in context["text_box_path"]]
        return position

    @staticmethod
    def _generated_id(context: dict[str, Any], body_paragraph_index: int | None, local_paragraph_index: int) -> str:
        parts: list[str] = []
        if context["table_path"]:
            table = context["table_path"][-1]
            parts.append(f"T{table['table_index'] + 1:02d}R{table['row_index'] + 1:02d}C{table['cell_index'] + 1:02d}")
        if context["text_box_path"]:
            parts.append(f"TB{context['text_box_path'][-1]['text_box_index'] + 1:02d}")
        if context["kind"] == "body" and body_paragraph_index is not None:
            parts.append(f"P{body_paragraph_index + 1:02d}")
        else:
            parts.append(f"P{local_paragraph_index + 1:02d}")
        return "".join(parts)


def extract_deep_targets(docx_path: str | pathlib.Path) -> list[dict[str, Any]]:
    """Extract deep targets from *docx_path*.

    Raises:
        WordDeepError: if the path is missing, is not a DOCX, python-docx is
            unavailable, or the package/XML cannot be parsed.
    """

    path = pathlib.Path(docx_path)
    if not path.exists():
        raise WordDeepError(f"file not found: {path}")
    if not path.is_file():
        raise WordDeepError(f"not a file: {path}")
    if path.suffix.lower() != ".docx":
        raise WordDeepError(f"unsupported file type: {path.suffix or '(none)'}; expected .docx")
    try:
        document = Document(path)
    except ImportError as exc:
        raise WordDeepError("python-docx is required for DOCX deep extraction") from exc
    except Exception as exc:
        raise WordDeepError(f"cannot open DOCX {path}: {type(exc).__name__}: {exc}") from exc

    try:
        return _DeepExtractor(document).extract()
    except WordDeepError:
        raise
    except Exception as exc:
        raise WordDeepError(f"failed to parse DOCX {path}: {type(exc).__name__}: {exc}") from exc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract paragraph/run-level targets from a DOCX file.")
    parser.add_argument("docx_path", nargs="?", help="DOCX file to parse")
    parser.add_argument("--input", dest="input_path", help="DOCX file to parse (alias for the positional argument)")
    parser.add_argument("--output", help="write JSON to this path instead of stdout")
    args = parser.parse_args(argv)
    path = args.input_path or args.docx_path
    if not path:
        parser.error("a DOCX path is required (positional or --input)")
    try:
        rows = extract_deep_targets(path)
        payload = json.dumps(rows, ensure_ascii=False, indent=2)
        if args.output:
            pathlib.Path(args.output).write_text(payload + "\n", encoding="utf-8")
        else:
            print(payload)
        return 0
    except (WordDeepError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
