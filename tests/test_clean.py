import pathlib

from engine.clean import clean_csv


def test_clean_csv_normalizes_dedups_and_flags(tmp_path: pathlib.Path):
    source = tmp_path / "data.csv"
    source.write_text("Sample ID,Value\nA,1\nA,1\nB,-999\nC,2\nD,100\n", encoding="utf-8")
    result = clean_csv(source, tmp_path / "out")
    assert result["status"] == "success"
    assert result["metrics"]["rows_before"] == 5
    assert result["metrics"]["rows_after"] == 4
    assert result["metrics"]["duplicates_removed"] == 1
    assert result["metrics"]["missing_cells"] == 1
    assert (tmp_path / "out" / "cleaned.csv").is_file()
    assert (tmp_path / "out" / "quality_report.json").is_file()
