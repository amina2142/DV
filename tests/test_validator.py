"""Tests: the chart spec validator (backend/nl_chart/validator.py)."""
import pytest

from backend.nl_chart.validator import validate_spec

COLS = {"Region": "categorical", "Year": "numeric", "Date": "datetime", "Sales": "numeric",
        "Qty": "numeric", "Flag": "boolean"}


def ok(spec, columns=COLS):
    r = validate_spec(spec, columns)
    assert r["ok"], r["message"]
    return r


def bad(spec, columns=COLS):
    r = validate_spec(spec, columns)
    assert r["ok"] is False and r["spec"] is None and r["sentence"] is None
    assert isinstance(r["message"], str) and r["message"]
    return r


# ---- valid specs ------------------------------------------------------------------
def test_bar_chart_and_sentence():
    r = ok({"chart": "bar", "category": "Region", "value": "Sales", "aggregation": "mean"})
    assert r["spec"] == {"chart": "bar", "category": "Region", "value": "Sales",
                         "aggregation": "mean", "filters": []}
    assert r["sentence"] == "Bar chart of average Sales by Region"


def test_default_aggregation_is_sum():
    r = ok({"chart": "line", "category": "Date", "value": "Sales"})
    assert r["spec"]["aggregation"] == "sum" and r["sentence"] == "Line chart of total Sales by Date"


def test_count_does_not_need_a_value():
    r = ok({"chart": "pie", "category": "Region", "aggregation": "count"})
    assert "value" not in r["spec"] and r["sentence"] == "Pie chart of number of rows by Region"
    assert ok({"chart": "bar", "category": "Year", "aggregation": "count"})


def test_every_chart_type():
    assert ok({"chart": "scatter", "category": "Qty", "value": "Sales"})["sentence"] == "Scatter plot of Sales vs Qty"
    assert ok({"chart": "histogram", "value": "Sales"})["sentence"] == "Histogram of Sales"
    assert ok({"chart": "box", "value": "Sales"})["sentence"] == "Box plot of Sales"
    assert ok({"chart": "box", "value": "Sales", "category": "Region"})["sentence"] == "Box plot of Sales by Region"
    assert ok({"chart": "heatmap"})["sentence"] == "Correlation heatmap"


def test_chart_name_is_case_insensitive_and_extra_fields_are_dropped():
    r = ok({"chart": " Histogram ", "value": "Sales", "category": "Region", "aggregation": "sum", "junk": 1})
    assert r["spec"] == {"chart": "histogram", "value": "Sales", "filters": []}


def test_filters_are_kept_normalised_and_shown_in_the_sentence():
    r = ok({"chart": "bar", "category": "Region", "value": "Sales",
            "filters": [{"column": "Year", "op": ">=", "value": 2022}]})
    assert r["spec"]["filters"] == [{"column": "Year", "op": ">=", "value": "2022"}]
    assert r["sentence"].endswith("where Year >= 2022")


def test_title_and_color():
    r = ok({"chart": "bar", "category": "Region", "value": "Sales", "title": "  My title ", "color": "#ff9220"})
    assert r["spec"]["title"] == "My title" and r["spec"]["color"] == "#FF9220"
    r = ok({"chart": "bar", "category": "Region", "value": "Sales", "color": "Flag"})
    assert r["spec"]["color"] == "Flag"                                # color-by column


@pytest.mark.parametrize("title,color", [(5, 5), ("", "red"), ({"a": 1}, "#12"), (None, "Sales"), (["x"], ["#FFFFFF"])])
def test_invalid_title_and_color_are_ignored_not_rejected(title, color):
    r = ok({"chart": "bar", "category": "Region", "value": "Sales", "title": title, "color": color})
    assert "title" not in r["spec"] and "color" not in r["spec"]


def test_color_is_dropped_where_it_makes_no_sense():
    assert "color" not in ok({"chart": "pie", "category": "Region", "aggregation": "count", "color": "#FFFFFF"})["spec"]
    assert "color" not in ok({"chart": "histogram", "value": "Sales", "color": "Flag"})["spec"]   # column, not hex
    assert ok({"chart": "histogram", "value": "Sales", "color": "#FFFFFF"})["spec"]["color"] == "#FFFFFF"


# ---- never raises -------------------------------------------------------------------
@pytest.mark.parametrize("junk", [None, 5, 3.5, "bar chart", [], ["bar"], {}, {"chart": None}, {"chart": 7},
                                  {"chart": ["bar"]}, {"chart": "donut"}, {"chart": {"a": 1}}, object(), True])
def test_junk_specs_never_raise(junk):
    bad(junk)


@pytest.mark.parametrize("junk_cols", [None, "x", [], 5, {"A": "weird"}, {1: "numeric"}])
def test_junk_columns_never_raise(junk_cols):
    r = validate_spec({"chart": "histogram", "value": "Sales"}, junk_cols)
    assert r["ok"] is False and r["message"]


@pytest.mark.parametrize("field,value", [("category", 5), ("category", ["Region"]), ("value", {"a": 1}),
                                         ("aggregation", 5), ("aggregation", ["sum"]), ("filters", "Year>1"),
                                         ("filters", 5), ("filters", [5]), ("filters", [None]),
                                         ("filters", [{"column": ["x"], "op": 1, "value": 2}])])
def test_wrong_field_types_never_raise(field, value):
    spec = {"chart": "bar", "category": "Region", "value": "Sales"}
    spec[field] = value
    r = validate_spec(spec, COLS)
    assert isinstance(r["ok"], bool)


# ---- rejections: each with a plain message ---------------------------------------------
def test_unknown_column_suggests_but_never_substitutes():
    r = bad({"chart": "bar", "category": "Regio", "value": "Sales"})
    assert r["message"] == "I could not find a column called 'Regio'. Did you mean 'Region'?"
    assert r["suggestion"] == "Region"
    assert bad({"chart": "bar", "category": "region", "value": "Sales"})["suggestion"] == "Region"
    r = bad({"chart": "bar", "category": "Zzz", "value": "Sales"})
    assert r["suggestion"] is None and "Did you mean" not in r["message"]


def test_aggregation_must_fit_the_column():
    r = bad({"chart": "bar", "category": "Region", "value": "Flag", "aggregation": "mean"})
    assert "numeric" in r["message"]
    bad({"chart": "bar", "category": "Region", "value": "Region", "aggregation": "sum"})
    bad({"chart": "bar", "category": "Region", "value": "Sales", "aggregation": "median"})
    assert ok({"chart": "bar", "category": "Region", "value": "Region", "aggregation": "count"})


def test_role_rules():
    assert "categorical" in bad({"chart": "pie", "category": "Sales", "value": "Qty"})["message"]
    bad({"chart": "pie", "category": "Region", "value": "Region", "aggregation": "mean"})
    bad({"chart": "bar", "value": "Sales"})                              # no category
    bad({"chart": "bar", "category": "Region"})                          # sum without value
    bad({"chart": "scatter", "category": "Region", "value": "Sales"})    # x not numeric
    bad({"chart": "scatter", "category": "Qty"})                         # no y
    bad({"chart": "histogram"})
    bad({"chart": "histogram", "value": "Region"})
    bad({"chart": "box", "value": "Sales", "category": "Qty"})           # grouping must be categorical


def test_heatmap_needs_two_numeric_columns():
    assert "two numeric" in bad({"chart": "heatmap"}, {"A": "numeric", "B": "categorical"})["message"]
    assert ok({"chart": "heatmap"}, {"A": "numeric", "B": "numeric"})


@pytest.mark.parametrize("flt", [
    {"column": "Year", "op": "~", "value": 1}, {"column": "Nope", "op": "==", "value": 1},
    {"column": "Year", "op": ">", "value": "abc"}, {"column": "Region", "op": ">", "value": "A"},
    {"column": "Date", "op": ">=", "value": "someday"}, {"column": "Year", "op": "==", "value": None},
    {"column": "Year", "op": "==", "value": [1, 2]}, {"column": "Flag", "op": "==", "value": "perhaps"},
])
def test_bad_filters_are_rejected(flt):
    bad({"chart": "bar", "category": "Region", "value": "Sales", "filters": [flt]})


def test_too_many_filters():
    flt = {"column": "Year", "op": ">", "value": 1}
    bad({"chart": "bar", "category": "Region", "value": "Sales", "filters": [flt] * 11})


def test_validate_does_not_change_the_input():
    spec = {"chart": "bar", "category": "Region", "value": "Sales", "filters": [{"column": "Year", "op": ">", "value": 1}]}
    import copy
    before = copy.deepcopy(spec)
    validate_spec(spec, COLS)
    assert spec == before
