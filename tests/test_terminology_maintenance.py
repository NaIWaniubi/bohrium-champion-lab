import csv
import json
import pathlib
import subprocess
import sys

from engine.terminology_maintenance import maintain_terminology


def _write_csv(path: pathlib.Path, rows: list[dict[str, str]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: pathlib.Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _card(
    source_id: str,
    quote: str,
    *,
    status: str = "confirmed",
    read_scope: str = "abstract",
    locator: str = "p. 1",
) -> dict[str, object]:
    return {
        "source_id": source_id,
        "title": f"Source {source_id}",
        "status": status,
        "read_scope": read_scope,
        "locator": locator,
        "quote": quote,
    }


def _base_paths(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    old_table = tmp_path / "old.csv"
    changes = tmp_path / "changes.json"
    cards = tmp_path / "source-cards"
    output = tmp_path / "out"
    cards.mkdir()
    return old_table, changes, cards, output


def test_confirmed_add_preserves_source_quote_and_revision_reason(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh", "source_id", "source_quote", "status"])
    quote = "Pore volume (孔容) is the volume accessible to gas molecules."
    _write_json(
        changes,
        {
            "requests": [
                {
                    "request_id": "R1",
                    "action": "add",
                    "term_id": "T1",
                    "en": "Pore volume",
                    "zh": "孔容",
                    "source_id": "S1",
                    "source_quote": quote,
                    "revision_reason": "Add a source-backed term requested by the editor.",
                }
            ]
        },
    )
    _write_json(cards / "S1.json", _card("S1", quote))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["status"] == "success"
    assert len(report["added"]) == 1
    added = report["added"][0]
    assert added["id"] == "T1"
    assert added["status"] == "confirmed"
    assert added["source_quote"] == quote
    assert added["revision_reason"] == "Add a source-backed term requested by the editor."
    assert added["applied"] is True
    assert report["changes"][0]["before"] is None
    assert report["changes"][0]["after"]["zh"] == "孔容"
    assert (output / "added.csv").is_file()
    assert (output / "changes.json").is_file()
    assert (output / "terms.json").is_file()


def test_modify_and_keep_preserve_stable_ids_and_field_audit(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    old_quote = "Pore volume (孔容) is an established term."
    new_quote = "Pore volume (孔容), also called pore-volume capacity (孔隙体积), is measured by gas adsorption."
    _write_csv(
        old_table,
        [
            {
                "id": "T1",
                "en": "Pore volume",
                "zh": "孔容",
                "source_id": "S1",
                "source_quote": old_quote,
                "status": "confirmed",
            },
            {
                "id": "T2",
                "en": "BET surface area",
                "zh": "BET 比表面积",
                "source_id": "S2",
                "source_quote": "BET surface area (BET 比表面积) is reported.",
                "status": "confirmed",
            },
        ],
        ["id", "en", "zh", "source_id", "source_quote", "status"],
    )
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "modify",
                "term_id": "T1",
                "zh": "孔隙体积",
                "aliases": "孔容",
                "source_id": "S1",
                "source_quote": new_quote,
                "revision_reason": "Use the more specific Chinese expression while retaining the old form as an alias.",
            },
            {"request_id": "R2", "action": "keep", "term_id": "T2"},
        ],
    )
    _write_json(cards / "S1.json", _card("S1", new_quote))
    _write_json(cards / "S2.json", _card("S2", "BET surface area (BET 比表面积) is reported."))

    report = maintain_terminology(old_table, changes, cards, output)

    modified = next(item for item in report["modified"] if item["id"] == "T1")
    assert modified["id"] == "T1"
    assert modified["before"]["zh"] == "孔容"
    assert modified["after"]["zh"] == "孔隙体积"
    assert modified["field_changes"]["zh"] == {"before": "孔容", "after": "孔隙体积"}
    assert modified["source_quote"] == new_quote
    assert modified["revision_reason"].startswith("Use the more specific")
    retained = next(item for item in report["retained"] if item["id"] == "T2")
    assert retained["status"] == "confirmed"
    assert retained["source_quote"] == "BET surface area (BET 比表面积) is reported."
    assert retained["revision_reason"]


def test_delete_and_merge_are_audited_with_merge_destination(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    rows = [
        {"id": "T1", "en": "Old term", "zh": "旧术语", "source_id": "S1", "source_quote": "Old term (旧术语).", "status": "confirmed"},
        {"id": "T2", "en": "Pore-volume", "zh": "孔容", "source_id": "S2", "source_quote": "Pore-volume (孔容).", "status": "confirmed"},
        {"id": "T3", "en": "Pore volume", "zh": "孔容", "source_id": "S3", "source_quote": "Pore volume (孔容).", "status": "confirmed"},
    ]
    _write_csv(old_table, rows, ["id", "en", "zh", "source_id", "source_quote", "status"])
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "delete",
                "term_id": "T1",
                "source_id": "S1",
                "source_quote": "Old term (旧术语).",
                "revision_reason": "Remove the obsolete duplicate.",
            },
            {
                "request_id": "R2",
                "action": "merge",
                "term_id": "T2",
                "merge_into": "T3",
                "source_id": "S2",
                "source_quote": "Pore-volume (孔容).",
                "revision_reason": "Merge the hyphenated duplicate into the canonical term.",
            },
        ],
    )
    for source_id, quote in (("S1", "Old term (旧术语)."), ("S2", "Pore-volume (孔容)."), ("S3", "Pore volume (孔容).")):
        _write_json(cards / f"{source_id}.json", _card(source_id, quote))

    report = maintain_terminology(old_table, changes, cards, output)

    deleted = {item["id"]: item for item in report["deleted"]}
    assert deleted["T1"]["applied"] is True
    assert deleted["T1"]["revision_reason"] == "Remove the obsolete duplicate."
    assert deleted["T2"]["applied"] is True
    assert deleted["T2"]["merged_into"] == "T3"
    merged = next(item for item in report["modified"] if item["id"] == "T3")
    assert "Pore-volume" in merged["after"]["aliases"]
    active_ids = {item["id"] for item in report["terms"]}
    assert active_ids == {"T3"}


def test_missing_status_when_source_card_is_not_provided(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    quote = "Hysteresis loop (回滞环) is observed."
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "add",
                "term_id": "T1",
                "en": "Hysteresis loop",
                "zh": "回滞环",
                "source_id": "S-missing",
                "source_quote": quote,
                "revision_reason": "Attempt to add the requested term.",
            }
        ],
    )

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["status"] == "partial"
    assert report["added"][0]["status"] == "missing"
    assert report["added"][0]["source_quote"] == quote
    assert report["added"][0]["applied"] is False
    assert report["pending"][0]["status"] == "missing"
    assert report["terms"] == []


def test_unread_status_when_source_card_exists_but_was_not_read(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "add",
                "term_id": "T1",
                "en": "Pore size",
                "zh": "孔径",
                "source_id": "S1",
                "revision_reason": "Add after the source is read.",
            }
        ],
    )
    _write_json(cards / "S1.json", _card("S1", "", status="unread", read_scope=""))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["added"][0]["status"] == "unread"
    assert report["added"][0]["applied"] is False
    assert report["pending"][0]["revision_reason"] == "Add after the source is read."


def test_access_failed_status_blocks_delete_without_silent_removal(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    quote = "Pore width (孔宽) is distinct from pore size."
    _write_csv(
        old_table,
        [{"id": "T1", "en": "Pore width", "zh": "孔宽", "source_id": "S1", "source_quote": quote, "status": "confirmed"}],
        ["id", "en", "zh", "source_id", "source_quote", "status"],
    )
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "delete",
                "term_id": "T1",
                "source_id": "S1",
                "source_quote": quote,
                "revision_reason": "Requested deletion, but source access must be checked first.",
            }
        ],
    )
    _write_json(cards / "S1.json", _card("S1", quote, status="access_failed", read_scope=""))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["deleted"][0]["status"] == "access_failed"
    assert report["deleted"][0]["applied"] is False
    assert report["deleted"][0]["source_quote"] == quote
    assert [item["id"] for item in report["terms"]] == ["T1"]
    assert report["pending"][0]["status"] == "access_failed"


def test_concept_mismatch_status_requires_quote_support(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    quote = "Surface area (表面积) is measured by nitrogen adsorption."
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "add",
                "term_id": "T1",
                "en": "Pore volume",
                "zh": "孔容",
                "source_id": "S1",
                "source_quote": quote,
                "revision_reason": "Check whether the source supports the proposed concept.",
            }
        ],
    )
    _write_json(cards / "S1.json", _card("S1", quote))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["added"][0]["status"] == "concept_mismatch"
    assert report["added"][0]["applied"] is False
    assert report["pending"][0]["status"] == "concept_mismatch"


def test_untouched_old_term_is_retained_with_original_quote(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    quote = "Pore volume (孔容) is source-backed."
    _write_csv(
        old_table,
        [{"id": "T1", "en": "Pore volume", "zh": "孔容", "source_id": "S1", "source_quote": quote, "status": "confirmed"}],
        ["id", "en", "zh", "source_id", "source_quote", "status"],
    )
    _write_json(changes, [])
    _write_json(cards / "S1.json", _card("S1", quote))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["retained"][0]["id"] == "T1"
    assert report["retained"][0]["source_quote"] == quote
    assert report["retained"][0]["revision_reason"] == "No change requested; retained unchanged."
    assert report["changes"][0]["action"] == "keep"
    assert report["changes"][0]["before"] == report["changes"][0]["after"]


def test_changes_key_and_terms_csv_compatibility(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    quote = "Pore volume (孔容) is source-backed."
    _write_json(
        changes,
        {
            "case_id": "C03",
            "changes": [
                {
                    "request_id": "R1",
                    "action": "add",
                    "term_id": "T1",
                    "en": "Pore volume",
                    "zh": "孔容",
                    "source_id": "S1",
                    "source_quote": quote,
                    "revision_reason": "Add the canonical term.",
                }
            ],
        },
    )
    _write_json(cards / "S1.json", _card("S1", quote))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["case_id"] == "C03"
    assert report["metrics"]["terms"] == 1
    assert (output / "terms.csv").is_file()
    assert (output / "terminology.csv").is_file()


def test_english_alias_alone_cannot_confirm_chinese_concept(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    quote = "Pore-volume is measured by gas adsorption."
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "add",
                "term_id": "T1",
                "en": "Pore volume",
                "zh": "孔容",
                "aliases": "Pore-volume",
                "source_id": "S1",
                "source_quote": quote,
                "revision_reason": "Check the bilingual correspondence.",
            }
        ],
    )
    _write_json(cards / "S1.json", _card("S1", quote))

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["added"][0]["status"] == "concept_mismatch"
    assert report["added"][0]["applied"] is False


def test_markdown_card_body_can_supply_the_source_quote(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    quote = "Pore volume (孔容) is described in the abstract."
    _write_json(
        changes,
        [
            {
                "request_id": "R1",
                "action": "add",
                "term_id": "T1",
                "en": "Pore volume",
                "zh": "孔容",
                "source_id": "S1",
                "revision_reason": "Add the term from the supplied source card.",
            }
        ],
    )
    (cards / "S1.md").write_text(
        "---\nsource_id: S1\nstatus: confirmed\nread_scope: abstract\nlocator: p. 1\n---\n" + quote,
        encoding="utf-8",
    )

    report = maintain_terminology(old_table, changes, cards, output)

    assert report["added"][0]["status"] == "confirmed"
    assert report["added"][0]["source_quote"] == quote


def test_cli_emits_machine_readable_summary(tmp_path: pathlib.Path):
    old_table, changes, cards, output = _base_paths(tmp_path)
    _write_csv(old_table, [], ["id", "en", "zh"])
    _write_json(changes, [])
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "engine.terminology_maintenance",
            "--old-table",
            str(old_table),
            "--changes",
            str(changes),
            "--source-cards",
            str(cards),
            "--output-dir",
            str(output),
        ],
        cwd=pathlib.Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    summary = json.loads(completed.stdout)
    assert summary["status"] == "partial"
    assert summary["metrics"]["added"] == 0
    assert (output / "maintenance_report.json").is_file()
