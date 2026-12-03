import json
import pathlib

from engine.ppt import generate_ppt


def test_generate_ppt_and_previews(tmp_path: pathlib.Path):
    outline = tmp_path / "outline.json"
    outline.write_text(json.dumps({"title": "Research", "slides": [{"title": "Introduction", "bullets": ["First point", "Second point"], "notes": "Speaker notes"}]}), encoding="utf-8")
    result = generate_ppt(outline, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["slides"] == 1
    assert (tmp_path / "out" / "slides.pptx").is_file()
    assert (tmp_path / "out" / "previews" / "slide-01.png").is_file()
    assert (tmp_path / "out" / "preview.html").is_file()
