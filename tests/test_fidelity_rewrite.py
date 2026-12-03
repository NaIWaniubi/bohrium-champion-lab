import json
import pathlib

from docx import Document
from docx.enum.text import WD_COLOR_INDEX

from engine.fidelity_rewrite import process


def test_fidelity_rewrite_coverage_and_spans(tmp_path: pathlib.Path):
    doc = Document()
    p = doc.add_paragraph()
    r = p.add_run("E01 The model improved accuracy by 50% [1].")
    r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    p2 = doc.add_paragraph()
    r2 = p2.add_run("E02 It is important to note that the study used 20 samples.")
    r2.font.highlight_color = WD_COLOR_INDEX.YELLOW
    docx = tmp_path / "manuscript.docx"
    doc.save(docx)
    rewrites = tmp_path / "rewrites.json"
    rewrites.write_text(json.dumps({"case_id": "C01", "rewrites": [
        {"id": "E01", "rewritten": "The model improved accuracy by 50% [1].", "fidelity_notes": "No change needed."},
        {"id": "E02", "rewritten": "The study used 20 samples.", "fidelity_notes": "Removed filler only."}
    ]}), encoding="utf-8")
    result = process(docx, rewrites, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["targets"] == 2
    assert result["metrics"]["fidelity_failures"] == 0
    assert (tmp_path / "out" / "fidelity_checklist.md").is_file()
