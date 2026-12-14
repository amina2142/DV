"""Tests: spec to Plotly chart (backend/charts.py)."""
import copy
import json

import numpy as np
import pandas as pd
import pytest

from backend.charts import MAX_POINTS, build_chart
from backend.data_io import DataError, prepare_types
from tests.sample_frames import sales

BAR = {"chart": "bar", "category": "Region", "value": "Sales", "aggregation": "sum"}
ALL_SPECS = [
    BAR,
    {"chart": "bar", "category": "Region", "value": "Sales", "aggregation": "mean", "color": "Flag"},
    {"chart": "line", "category": "Date", "value": "Sales"},
    {"chart": "line", "category": "Year", "value": "Sales", "aggregation": "max", "color": "#FF9220"},
    {"chart": "pie", "category": "Region", "aggregation": "count"},
    {"chart": "scatter", "category": "Qty", "value": "Sales"},
    {"chart": "scatter", "category": "Qty", "value": "Sales", "color": "Region"},
    {"chart": "histogram", "value": "Sales"},
    {"chart": "box", "value": "Sales"},
    {"chart": "box", "value": "Sales", "category": "Region"},
    {"chart": "heatmap"},
    {"chart": "bar", "category": "Region", "value": "Sales", "filters": [{"column": "Year", "op": ">=", "value": "2022"}]},
]


def chart(spec, theme="dark", frame=None):
    df, t = frame or sales()
    return build_chart(df, t, spec, theme)


# ---- general ------------------------------------------------------------------------
@pytest.mark.parametrize("spec", ALL_SPECS)
def test_every_chart_is_json_ready(spec):
    r = chart(spec)
    json.dumps(r)                                     # no NaN objects, numpy types or Timestamps left
    assert "NaN" not in json.dumps(r)
    fig = r["figure"]
    assert fig["data"] and fig["layout"]["title"]["text"] == r["title"]


@pytest.mark.parametrize("spec", ALL_SPECS)
def test_figures_are_accepted_by_real_plotly(spec):
    go = pytest.importorskip("plotly.graph_objects")   # skipped when plotly is not installed
    go.Figure(chart(spec)["figure"])                   # plotly checks every attribute name strictly


def test_inputs_are_not_changed():
    df, t = sales()
    df0, t0, spec0 = df.copy(), dict(t), copy.deepcopy(ALL_SPECS[-1])
    build_chart(df, t, ALL_SPECS[-1])
    pd.testing.assert_frame_equal(df, df0)
    assert t == t0 and ALL_SPECS[-1] == spec0


def test_title_defaults_to_the_sentence_and_can_be_overridden():
    r = chart(BAR)
    assert r["title"] == r["sentence"] == "Bar chart of total Sales by Region"
    assert chart({**BAR, "title": "Revenue"})["figure"]["layout"]["title"]["text"] == "Revenue"


# ---- bar / line / pie -----------------------------------------------------------------
def test_bar_values_and_order():
    r = chart(BAR)
    trace = r["figure"]["data"][0]
    assert trace["type"] == "bar"
    assert trace["x"] == ["A", "B", "C"] and trace["y"] == [400, 250, 300] or \
           dict(zip(trace["x"], trace["y"])) == {"A": 400, "B": 250, "C": 300}
    assert trace["y"] == sorted(trace["y"], reverse=True)              # biggest first
    assert r["figure"]["layout"]["xaxis"]["title"]["text"] == "Region"
    assert r["figure"]["layout"]["yaxis"]["title"]["text"] == "Total of Sales"


def test_bar_filter_changes_the_numbers_and_row_count():
    r = chart(ALL_SPECS[-1])
    trace = r["figure"]["data"][0]
    assert dict(zip(trace["x"], trace["y"])) == {"A": 300, "B": 200, "C": 300}
    assert r["rows_used"] == 5 and "where Year >= 2022" in r["sentence"]


def test_bar_with_color_by_makes_one_trace_per_group():
    r = chart({"chart": "bar", "category": "Region", "value": "Sales", "color": "Flag"})
    assert [t["name"] for t in r["figure"]["data"]] == ["False", "True"]
    assert r["figure"]["layout"]["showlegend"] is True and r["figure"]["layout"]["barmode"] == "group"


def test_line_is_sorted_by_date_and_dates_are_text():
    r = chart({"chart": "line", "category": "Date", "value": "Sales"})
    trace = r["figure"]["data"][0]
    assert trace["x"][0] == "2021-03-01" and trace["x"] == sorted(trace["x"])
    assert trace["mode"] == "lines+markers" and r["figure"]["layout"]["xaxis"]["type"] == "date"


def test_line_with_numeric_category_keeps_numbers():
    trace = chart({"chart": "line", "category": "Year", "value": "Sales"})["figure"]["data"][0]
    assert trace["x"] == [2021, 2022] and trace["y"] == [150, 800]


def test_pie_is_a_donut_with_the_palette():
    r = chart({"chart": "pie", "category": "Region", "aggregation": "count"})
    trace = r["figure"]["data"][0]
    assert trace["type"] == "pie" and trace["hole"] > 0
    assert dict(zip(trace["labels"], trace["values"])) == {"A": 3, "B": 3, "C": 2}
    assert trace["marker"]["colors"][:2] == ["#5E9BE0", "#FF9220"]


def test_pie_rejects_negative_and_zero_totals():
    df = pd.DataFrame({"g": ["a", "b"], "v": [-1.0, 5.0]})
    with pytest.raises(DataError, match="negative"):
        build_chart(df, {"g": "categorical", "v": "numeric"}, {"chart": "pie", "category": "g", "value": "v"})
    df = pd.DataFrame({"g": ["a", "b"], "v": [0.0, 0.0]})
    with pytest.raises(DataError, match="zero"):
        build_chart(df, {"g": "categorical", "v": "numeric"}, {"chart": "pie", "category": "g", "value": "v"})


# ---- scatter / histogram / box / heatmap ---------------------------------------------------
def test_scatter_drops_missing_rows_and_says_so():
    r = chart({"chart": "scatter", "category": "Qty", "value": "Sales"})
    trace = r["figure"]["data"][0]
    assert len(trace["x"]) == 7 and None not in trace["y"]
    assert r["notes"] == ["1 row with a missing x or y value left out."]


def test_scatter_samples_large_data_repeatably_and_says_so():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"a": rng.random(6000), "b": rng.random(6000)})
    t = {"a": "numeric", "b": "numeric"}
    r1 = build_chart(df, t, {"chart": "scatter", "category": "a", "value": "b"})
    r2 = build_chart(df, t, {"chart": "scatter", "category": "a", "value": "b"})
    assert len(r1["figure"]["data"][0]["x"]) == MAX_POINTS
    assert r1["notes"] == [f"Showing a random sample of {MAX_POINTS:,} of 6,000 points."]
    assert r1["figure"] == r2["figure"]                                # same sample every time


def test_scatter_color_by_splits_groups():
    r = chart({"chart": "scatter", "category": "Qty", "value": "Sales", "color": "Region"})
    assert sorted(t["name"] for t in r["figure"]["data"]) == ["A", "B", "C"]


def test_histogram():
    r = chart({"chart": "histogram", "value": "Sales"})
    trace = r["figure"]["data"][0]
    assert trace["type"] == "histogram" and len(trace["x"]) == 7 and 5 <= trace["nbinsx"] <= 30
    assert r["notes"] == ["1 row with a missing 'Sales' value left out."]


def test_box_plot_single_and_grouped():
    one = chart({"chart": "box", "value": "Sales"})["figure"]["data"]
    assert len(one) == 1 and one[0]["boxpoints"] == "outliers" and len(one[0]["y"]) == 7
    grouped = chart({"chart": "box", "value": "Sales", "category": "Region"})["figure"]["data"]
    assert [t["name"] for t in grouped] == ["A", "B", "C"]
    assert grouped[0]["marker"]["color"] != grouped[1]["marker"]["color"]


def test_box_plot_with_too_many_groups_is_a_message():
    df = pd.DataFrame({"g": [f"g{i}" for i in range(60)], "v": range(60)})
    with pytest.raises(DataError, match="more than the 50"):
        build_chart(df, {"g": "categorical", "v": "numeric"}, {"chart": "box", "value": "v", "category": "g"})


def test_heatmap_is_a_correlation_matrix():
    r = chart({"chart": "heatmap"})
    trace = r["figure"]["data"][0]
    assert trace["x"] == trace["y"] == ["Year", "Sales", "Qty"]            # numeric columns only
    z = np.array(trace["z"], dtype=float)
    assert z.shape == (3, 3) and np.allclose(np.diag(z), 1) and np.allclose(z, z.T)
    assert trace["zmin"] == -1 and trace["zmax"] == 1


def test_heatmap_with_a_constant_column_has_empty_cells_not_a_crash():
    df = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [5.0, 5.0, 5.0], "c": [3.0, 1.0, 2.0]})
    r = build_chart(df, {k: "numeric" for k in df}, {"chart": "heatmap"})
    json.dumps(r)
    assert any("empty" in n for n in r["notes"])


# ---- theme and colors ----------------------------------------------------------------------
def test_dark_and_light_themes_use_the_design_tokens():
    dark, light = chart(BAR, "dark")["figure"]["layout"], chart(BAR, "light")["figure"]["layout"]
    assert dark["paper_bgcolor"] == dark["plot_bgcolor"] == "#1E1E1E"
    assert light["paper_bgcolor"] == light["plot_bgcolor"] == "#FFFFFF"
    assert dark["font"]["color"] == "#FFFFFF" and light["font"]["color"] == "#111111"
    assert dark["colorway"][:3] == ["#5E9BE0", "#FF9220", "#F95A64"]
    assert dark["xaxis"]["gridcolor"] == "rgba(80,80,80,0.35)"
    assert "Poppins" in dark["font"]["family"] and "Gambetta" in dark["title"]["font"]["family"]
    assert chart(BAR, "nonsense")["figure"]["layout"]["paper_bgcolor"] == "#1E1E1E"      # unknown theme: dark


def test_default_and_custom_series_color():
    assert chart(BAR)["figure"]["data"][0]["marker"]["color"] == "#5E9BE0"
    assert chart({**BAR, "color": "#FF9220"})["figure"]["data"][0]["marker"]["color"] == "#FF9220"
    h = chart({"chart": "histogram", "value": "Sales", "color": "#6CC25F"})["figure"]["data"][0]
    assert h["marker"]["color"] == "#6CC25F"


def test_axis_titles_keep_the_theme_styling():
    ax = chart(BAR)["figure"]["layout"]["xaxis"]
    assert ax["title"]["text"] == "Region" and ax["title"]["font"]["color"] == "#979797"


# ---- failures are messages ---------------------------------------------------------------------
@pytest.mark.parametrize("spec,words", [
    ({"chart": "bar", "category": "Nope", "value": "Sales"}, "could not find"),
    ({"chart": "pie", "category": "Sales", "value": "Qty"}, "categorical"),
    (None, "understand"),
    ({"chart": "donut"}, "chart type"),
    ({**BAR, "filters": [{"column": "Year", "op": ">", "value": "5000"}]}, "No rows match"),
])
def test_bad_requests_raise_a_plain_message(spec, words):
    with pytest.raises(DataError, match=words):
        chart(spec)


def test_all_missing_values_is_a_message():
    df = pd.DataFrame({"g": ["a", "b"], "v": [None, None]}).astype({"v": float})
    t = {"g": "categorical", "v": "numeric"}
    for spec in ({"chart": "bar", "category": "g", "value": "v"}, {"chart": "histogram", "value": "v"},
                 {"chart": "box", "value": "v"}):
        with pytest.raises(DataError):
            build_chart(df, t, spec)


def test_too_many_bar_categories_is_a_message():
    df = pd.DataFrame({"id": [f"x{i}" for i in range(80)], "v": range(80)})
    with pytest.raises(DataError, match="more than the 50"):
        build_chart(df, {"id": "categorical", "v": "numeric"}, {"chart": "bar", "category": "id", "value": "v"})


def test_works_on_a_completely_different_dataset():
    """No column names are built in: sensor data with other names and types."""
    df, t = prepare_types(pd.DataFrame({
        "machine": ["m1", "m1", "m2", "m2"], "temp_c": [70.5, 72.0, 65.0, 66.5],
        "pressure": [1.1, 1.2, 0.9, 1.0], "ok": ["yes", "yes", "no", "yes"]}))
    r = build_chart(df, t, {"chart": "bar", "category": "machine", "value": "temp_c", "aggregation": "mean"})
    assert dict(zip(r["figure"]["data"][0]["x"], r["figure"]["data"][0]["y"])) == {"m1": 71.25, "m2": 65.75}
    assert build_chart(df, t, {"chart": "scatter", "category": "pressure", "value": "temp_c"})["rows_used"] == 4
