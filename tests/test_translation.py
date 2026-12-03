import pathlib

from engine.translation import process_translation


def test_translation_preserves_protected_spans(tmp_path: pathlib.Path):
    source = tmp_path / "source.txt"
    source.write_text("The model improved accuracy by 50% (p = 0.03) [1].", encoding="utf-8")
    translation = tmp_path / "translation.md"
    translation.write_text("模型将准确率提升了 50% (p = 0.03) [1]。", encoding="utf-8")
    result = process_translation(source, translation, tmp_path / "out", {"glossary": {"accuracy": "准确率"}})
    assert result["status"] == "success"
    assert result["metrics"]["fidelity_ok"] is True
    assert (tmp_path / "out" / "translation_report.json").is_file()
