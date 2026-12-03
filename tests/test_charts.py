import pathlib

from engine.charts import generate_chart


def test_generate_chart_maps_rows(tmp_path: pathlib.Path):
    source = tmp_path / "data.csv"
    source.write_text("time,value\n0,1\n1,2\n2,4\n", encoding="utf-8")
    result = generate_chart(source, tmp_path / "out", {"kind": "line", "x_column": "time", "y_column": "value"})
    assert result["status"] == "success"
    assert result["metrics"]["points"] == 3
    assert result["metrics"]["png_rendered"] is True
    assert (tmp_path / "out" / "chart.svg").is_file()
    assert (tmp_path / "out" / "chart.png").is_file()
