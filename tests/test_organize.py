import pathlib

from engine.organize import FileOrganizer


def _setup(tmp_path: pathlib.Path):
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    (src / "a.txt").write_text("alpha", encoding="utf-8")
    (src / "a-copy.txt").write_text("alpha", encoding="utf-8")
    (src / "b.txt").write_text("beta", encoding="utf-8")
    return src, out


def test_plan_dedup_and_apply_idempotent(tmp_path: pathlib.Path):
    src, out = _setup(tmp_path)
    organizer = FileOrganizer(src, out)
    plan = organizer.plan(
        classify=lambda path, meta: "docs" if path.suffix == ".txt" else "other",
        name=lambda path, meta: path.name,
    )
    assert len(plan.operations) == 2
    assert len(plan.duplicates) == 1

    first = organizer.apply(plan)
    assert len(first["applied"]) == 2
    assert (out / "docs" / "a-copy.txt").is_file()
    assert (out / "docs" / "a-copy.txt.meta.json").is_file()

    second = organizer.apply(plan)
    assert len(second["applied"]) == 0
    assert len(second["skipped"]) == 2


def test_rollback_copy_and_move(tmp_path: pathlib.Path):
    src, out = _setup(tmp_path)
    organizer = FileOrganizer(src, out)
    plan = organizer.plan(classify=lambda p, m: "docs", name=lambda p, m: p.name)
    organizer.apply(plan, mode="copy")
    result = organizer.rollback()
    assert len(result["removed"]) == 2
    assert not (out / "docs" / "a.txt").exists()
    assert (src / "a.txt").exists()

    organizer2 = FileOrganizer(src, out)
    plan2 = organizer2.plan(classify=lambda p, m: "docs", name=lambda p, m: p.name)
    organizer2.apply(plan2, mode="move")
    result2 = organizer2.rollback()
    assert len(result2["restored"]) == 2
    assert (src / "a.txt").exists()
    assert (src / "b.txt").exists()
