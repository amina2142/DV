"""Tests for backend/report_io.py: report file (build, parse, load) and HTML export.

A small fake report store is used, so these tests need neither FastAPI nor the dataset store.
"""
import json

import pytest

from backend.data_io import DataError
from backend.report_io import (MAX_TITLE, build_config, clean_columns, clean_title, export_html,
                               load_config, parse_report_file, safe_filename)

TYPES = {"region": "categorical", "sales": "numeric"}


class FakeReport:
    """Same three methods that load_config uses on the real ReportStore."""

    def __init__(self, charts=()):
        self.charts = list(charts)

    def clear(self):
        self.charts = []

    def list(self):
        return list(self.charts)

    def add(self, spec, types):
        if spec["category"] not in types:                    # a non-dict spec raises TypeError here
            raise DataError(f"Column '{spec['category']}' does not exist.")
        self.charts.append(spec)
        return len(self.charts)


def bar(column="region"):
    return {"chart": "bar", "category": column, "value": "sales", "aggregation": "sum", "filters": []}


def good_file(**changes):
    return {"version": 1, "title": "Sales", "layout": {"columns": 1}, "charts": [bar()], **changes}


# ---- cleaners -------------------------------------------------------------------------
def test_clean_title_defaults_and_limits():
    assert clean_title("  My report ") == "My report"
    assert clean_title("") == clean_title("   ") == clean_title(None) == clean_title(5) == "Report"
    assert len(clean_title("x" * 500)) == MAX_TITLE


@pytest.mark.parametrize("value, expected", [(1, 1), (2, 2), (3, 2), (0, 2), (True, 2), ("1", 2), (None, 2), (1.0, 2)])
def test_clean_columns(value, expected):
    assert clean_columns(value) == expected


def test_safe_filename():
    assert safe_filename("Sales report 2024", "json") == "Sales_report_2024.json"
    assert safe_filename('../../a"b', "html") == "a_b.html"
    assert safe_filename("???", "json") == "report.json"
    assert safe_filename("", "html") == "Report.html"


# ---- save format ------------------------------------------------------------------------
def test_build_config_shape():
    assert build_config("  Sales ", 1, [bar()]) == {
        "version": 1, "title": "Sales", "layout": {"columns": 1}, "charts": [bar()]}
    config = build_config(None, 7, [])
    assert config["title"] == "Report" and config["layout"] == {"columns": 2}


def test_saved_file_loads_back_the_same():
    config = build_config("Sales", 1, [bar(), bar()])
    report = FakeReport()
    result = load_config(json.loads(json.dumps(config)), report, TYPES)
    assert report.list() == config["charts"]
    assert (result["title"], result["columns"], result["loaded"], result["skipped"]) == ("Sales", 1, 2, [])


# ---- reading a file -----------------------------------------------------------------------
def test_parse_report_file_accepts_json_with_bom():
    assert parse_report_file(b"\xef\xbb\xbf" + json.dumps(good_file()).encode()) == good_file()


@pytest.mark.parametrize("content", [b"", b"not json", b"\xff\xfe\x00", b"[" * 200000])
def test_parse_report_file_rejects_garbage(content):
    with pytest.raises(DataError, match="not a PyBI Studio report"):
        parse_report_file(content)


def test_parse_report_file_rejects_huge_file():
    with pytest.raises(DataError, match="too large"):
        parse_report_file(b" " * 2_000_000)


# ---- loading ----------------------------------------------------------------------------------
@pytest.mark.parametrize("raw", [None, [], "report", 5, {}, {"version": 2, "charts": []},
                                 {"version": True, "charts": []}, {"version": 1}, {"version": 1, "charts": "x"}])
def test_load_refuses_a_file_that_is_not_a_report_and_keeps_the_old_report(raw):
    report = FakeReport([bar()])
    with pytest.raises(DataError, match="not a PyBI Studio report"):
        load_config(raw, report, TYPES)
    assert report.list() == [bar()]


def test_load_replaces_the_old_report():
    report = FakeReport([bar("sales"), bar("sales")])
    result = load_config(good_file(), report, TYPES)
    assert report.list() == [bar()] and result["loaded"] == 1


def test_load_skips_charts_that_do_not_fit_and_lists_them():
    raw = good_file(charts=[bar(), {**bar("revenue"), "title": "Revenue by month"}, bar("country")])
    report = FakeReport()
    result = load_config(raw, report, TYPES)
    assert result["loaded"] == 1 and len(report.list()) == 1
    assert [(s["position"], s["label"]) for s in result["skipped"]] == [(2, "Revenue by month"), (3, "bar chart")]
    assert "revenue" in result["skipped"][0]["message"]


def test_load_survives_strange_chart_entries():
    raw = good_file(charts=["text", 5, None, [], {"chart": "bar"}, bar()])
    report = FakeReport()
    result = load_config(raw, report, TYPES)
    assert result["loaded"] == 1
    assert [s["position"] for s in result["skipped"]] == [1, 2, 3, 4, 5]
    assert all(s["message"] for s in result["skipped"])


def test_load_uses_defaults_for_bad_title_and_layout():
    for layout in (None, "wide", {}, {"columns": 9}, {"columns": "2"}):
        result = load_config(good_file(layout=layout, title=42), FakeReport(), TYPES)
        assert result["columns"] == 2 and result["title"] == "Report"


# ---- HTML export ---------------------------------------------------------------------------------
def figure(name="Sales"):
    return {"data": [{"type": "bar", "x": ["A"], "y": [1], "name": name}],
            "layout": {"margin": {"l": 64, "r": 24, "t": 56, "b": 56}, "title": {"text": "t"}}}


def ok(title="Sales by region", sentence="Bar chart, sum of sales by region", notes=(), fig=None):
    return {"index": 0, "ok": True, "spec": bar(), "chart": {
        "figure": fig or figure(), "title": title, "sentence": sentence, "rows_used": 1200, "notes": list(notes)}}


def failed(message="Column 'x' does not exist."):
    return {"index": 1, "ok": False, "spec": bar("x"), "message": message}


def test_export_is_a_complete_page_with_one_plot_per_chart():
    page = export_html("Sales report", 2, [ok(), failed()], "dark", "sales.csv", plotly_js="/*plotly*/")
    assert page.startswith("<!doctype html>") and page.endswith("</html>")
    assert "<title>Sales report</title>" in page and "Dataset: sales.csv" in page
    assert page.count('class="plot"') == 1 and 'id="plot-0"' in page      # the failed chart has no plot
    assert "1,200 rows" in page and "Column &#x27;x&#x27; does not exist." in page
    assert "/*plotly*/" in page and "cdn.plot.ly" not in page


def test_export_without_local_plotly_uses_the_cdn():
    page = export_html("R", 2, [ok()])
    assert '<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>' in page


def test_export_escapes_text_from_the_user():
    evil = "<script>alert(1)</script>"
    page = export_html(evil, 2, [ok(title=evil, sentence=evil, notes=[evil]), failed(evil)], dataset_name=evil)
    assert evil not in page and "&lt;script&gt;" in page


def test_export_data_cannot_close_the_script():
    page = export_html("R", 2, [ok(fig=figure("</script><b>x</b><!--"))], plotly_js="var a='</script>';")
    assert page.count("</script>") == 2          # exactly: the Plotly script and the figures script
    assert "<!--" not in page and "<b>" not in page
    start = page.index("var figures = ") + len("var figures = ")
    figures = json.loads(page[start:page.index(";\nif (!window.Plotly)", start)])
    assert figures[0]["data"][0]["name"] == "</script><b>x</b><!--"      # < is read back as "<"


def test_export_layout_and_theme():
    two = export_html("R", 2, [ok()], "dark")
    one = export_html("R", 1, [ok()], "light")
    assert "repeat(2,minmax(0,1fr))" in two and "repeat(1,minmax(0,1fr))" in one
    assert "#111111" in two and "#EFEFEF" in one
    assert "#EFEFEF" not in export_html("R", 2, [ok()], "no-such-theme")      # unknown theme falls back to dark


def test_export_subtitle_skips_sentence_when_title_is_the_sentence():
    page = export_html("R", 2, [ok(title="Same", sentence="Same")])
    assert '<p class="sub">1,200 rows</p>' in page


def test_export_with_no_charts_says_so():
    assert "This report has no charts." in export_html("R", 2, [])
