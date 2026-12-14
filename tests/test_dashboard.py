"""Tests for the dashboard logic and the report list (no web server needed).

The table below is small enough to check every number by hand.
"""
import pandas as pd
import pytest

from backend import dashboard
from backend.data_io import DataError
from backend.report_store import MAX_CHARTS, ReportStore


@pytest.fixture
def table():
    df = pd.DataFrame({
        "Group": ["A", "B", "A", "C", None],
        "Score": [10.0, 20.0, 30.0, 40.0, 50.0],
        "Year": [2021, 2022, 2022, 2023, 2023],
        "Active": [True, False, True, True, False],
        "When": pd.to_datetime(["2023-01-01 10:00", "2023-01-05 15:30", "2023-02-01 09:00",
                                "2023-03-01 09:00", "2023-04-01 09:00"]),
    })
    types = {"Group": "categorical", "Score": "numeric", "Year": "numeric",
             "Active": "boolean", "When": "datetime"}
    return df, types


# ---- filter options -------------------------------------------------------------
def test_filter_options_cover_every_column_type(table):
    df, types = table
    info = {c["name"]: c for c in dashboard.filter_options(df, types)}
    assert list(info) == ["Group", "Score", "Year", "Active", "When"]          # table order
    assert info["Group"]["values"][0] == {"value": "A", "count": 2}            # most frequent first
    assert info["Group"]["unique"] == 3 and info["Group"]["missing"] == 1
    assert (info["Score"]["min"], info["Score"]["max"]) == (10, 50)
    assert [v["count"] for v in info["Active"]["values"]] == [3, 2]            # true, false
    assert (info["When"]["min"], info["When"]["max"]) == ("2023-01-01", "2023-04-01")


def test_filter_options_limits_long_value_lists():
    df = pd.DataFrame({"Id": [f"id{i}" for i in range(80)]})
    info = dashboard.filter_options(df, {"Id": "categorical"})[0]
    assert len(info["values"]) == dashboard.MAX_OPTION_VALUES
    assert info["unique"] == 80                    # the page can say "showing 50 of 80"


def test_filter_options_survive_all_missing_columns():
    df = pd.DataFrame({"X": [None, None], "D": pd.to_datetime([None, None])})
    info = {c["name"]: c for c in dashboard.filter_options(df, {"X": "numeric", "D": "datetime"})}
    assert info["X"]["min"] is None and info["D"]["max"] is None


# ---- reading and applying filters ----------------------------------------------------
def test_parse_filters():
    assert dashboard.parse_filters("") == []
    assert dashboard.parse_filters('[{"column": "A", "values": ["x"]}]') == [{"column": "A", "values": ["x"]}]
    with pytest.raises(DataError):
        dashboard.parse_filters("not json")
    with pytest.raises(DataError):
        dashboard.parse_filters('{"column": "A"}')


def test_date_upper_limit_includes_the_whole_day(table):
    df, types = table
    rows = dashboard.filtered(df, types, [{"column": "When", "min": "2023-01-05", "max": "2023-01-05"}])
    assert len(rows) == 1                          # 2023-01-05 15:30 is kept
    assert len(df) == 5                            # the original table is untouched


def test_bad_filters_give_a_plain_message(table):
    df, types = table
    with pytest.raises(DataError):
        dashboard.filtered(df, types, [{"column": "Nope", "values": ["x"]}])
    with pytest.raises(DataError):
        dashboard.filtered(df, types, [{"column": "Score", "min": "abc"}])
    with pytest.raises(DataError):
        dashboard.filtered(df, types, "not a list")


# ---- KPIs and export ------------------------------------------------------------------
def test_kpis_follow_the_filters(table):
    df, types = table
    k = dashboard.kpi_summary(df, types, "Score", [{"column": "Group", "values": ["A"]}])
    assert (k["records"], k["total_records"]) == (2, 5)
    assert (k["count"], k["sum"], k["mean"], k["min"], k["max"]) == (2, 40, 20, 10, 30)


def test_kpis_without_a_column_only_count_records(table):
    df, types = table
    k = dashboard.kpi_summary(df, types, None, [{"column": "Score", "min": 25}])
    assert (k["records"], k["total_records"], k["sum"]) == (3, 5, None)


def test_kpis_for_a_text_column_have_no_sum(table):
    df, types = table
    k = dashboard.kpi_summary(df, types, "Group", [])
    assert k["count"] == 4 and k["sum"] is None


def test_filtered_csv_has_header_and_matching_rows_only(table):
    df, types = table
    text = dashboard.filtered_csv(df, types, [{"column": "Group", "values": ["B"]}]).decode("utf-8-sig")
    lines = text.strip().splitlines()
    assert lines[0].startswith("Group,Score") and len(lines) == 2 and lines[1].startswith("B,20")


# ---- drawing the report -------------------------------------------------------------------
BAR = {"chart": "bar", "category": "Group", "value": "Score", "aggregation": "sum", "filters": []}


def test_render_report_draws_each_chart_and_reports_failures_separately(table):
    df, types = table
    bad = {"chart": "bar", "category": "Gone", "value": "Score", "aggregation": "sum", "filters": []}
    results = dashboard.render_report(df, types, [BAR, bad], [], "dark")
    assert results[0]["ok"] and results[0]["chart"]["figure"]["data"]
    assert not results[1]["ok"] and "Gone" in results[1]["message"]
    assert [r["index"] for r in results] == [0, 1]


def test_dashboard_filters_change_the_charts(table):
    df, types = table
    all_rows = dashboard.render_report(df, types, [BAR], [], "dark")[0]["chart"]
    only_a = dashboard.render_report(df, types, [BAR], [{"column": "Group", "values": ["A"]}], "dark")[0]["chart"]
    assert all_rows["rows_used"] == 5 and only_a["rows_used"] == 2
    assert only_a["figure"]["data"][0]["x"] == ["A"]


def test_filters_that_match_nothing_give_a_message_not_a_crash(table):
    df, types = table
    result = dashboard.render_report(df, types, [BAR], [{"column": "Score", "min": 1000}], "light")[0]
    assert not result["ok"] and "No rows" in result["message"]


def test_empty_report_renders_nothing(table):
    df, types = table
    assert dashboard.render_report(df, types, [], [], "dark") == []


def test_draw_chart_applies_dashboard_filters(table):
    df, types = table
    chart = dashboard.draw_chart(df, types, BAR, "dark", [{"column": "Year", "min": 2023}])
    assert chart["rows_used"] == 2


# ---- the report list --------------------------------------------------------------------
def test_report_add_replace_remove_and_move(table):
    _, types = table
    r = ReportStore()
    assert r.add(BAR, types) == 1
    hist = {"chart": "histogram", "value": "Score"}
    assert r.add(hist, types) == 2
    assert [c["chart"] for c in r.list()] == ["bar", "histogram"]

    r.move(1, "up")
    assert [c["chart"] for c in r.list()] == ["histogram", "bar"]
    r.move(0, "up")                                     # already first: nothing happens
    assert [c["chart"] for c in r.list()] == ["histogram", "bar"]

    r.replace(0, {"chart": "box", "value": "Score"}, types)
    assert r.list()[0]["chart"] == "box"
    r.remove(1)
    assert len(r.list()) == 1
    r.clear()
    assert r.list() == []


def test_report_stores_the_cleaned_spec(table):
    _, types = table
    r = ReportStore()
    r.add({"chart": "BAR", "category": "Group", "value": "Score", "title": "  My chart  ", "junk": 1}, types)
    saved = r.list()[0]
    assert saved["chart"] == "bar" and saved["aggregation"] == "sum"      # default aggregation filled in
    assert saved["title"] == "My chart" and "junk" not in saved


def test_report_rejects_bad_specs_and_bad_positions(table):
    _, types = table
    r = ReportStore()
    with pytest.raises(DataError):
        r.add({"chart": "pie", "category": "Score", "value": "Score"}, types)   # pie needs categorical
    with pytest.raises(DataError):
        r.add(None, types)
    with pytest.raises(DataError):
        r.remove(0)
    with pytest.raises(DataError):
        r.replace(3, BAR, types)
    r.add(BAR, types)
    with pytest.raises(DataError):
        r.move(0, "sideways")


def test_report_has_a_size_limit(table):
    _, types = table
    r = ReportStore()
    for _ in range(MAX_CHARTS):
        r.add(BAR, types)
    with pytest.raises(DataError):
        r.add(BAR, types)


def test_list_returns_a_copy(table):
    _, types = table
    r = ReportStore()
    r.add(BAR, types)
    r.list()[0]["chart"] = "line"
    assert r.list()[0]["chart"] == "bar"
