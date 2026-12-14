"""Tests: filters, aggregation and KPIs."""
import pandas as pd
import pytest

from backend.analytics import aggregate, apply_filters, kpis
from backend.data_io import DataError
from tests.sample_frames import sales


def f(column, op, value):
    return {"column": column, "op": op, "value": value}


# ---- filters ------------------------------------------------------------------
def test_numeric_operators():
    df, t = sales()
    assert len(apply_filters(df, t, [f("Year", ">=", "2022")])) == 5
    assert len(apply_filters(df, t, [f("Year", "==", 2021)])) == 3
    assert len(apply_filters(df, t, [f("Year", "<", "2022")])) == 3
    assert len(apply_filters(df, t, [f("Year", "!=", "2021")])) == 5
    assert len(apply_filters(df, t, [f("Qty", ">", "2"), ])) == 2
    assert len(apply_filters(df, t, [f("Qty", "<=", "1")])) == 4


def test_filters_are_combined_with_and():
    df, t = sales()
    out = apply_filters(df, t, [f("Year", ">=", "2022"), f("Region", "==", "A")])
    assert out["Sales"].tolist() == [200, 100]


def test_categorical_equality_and_inequality():
    df, t = sales()
    assert len(apply_filters(df, t, [f("Region", "==", "B")])) == 3
    assert len(apply_filters(df, t, [f("Region", "!=", "B")])) == 5


def test_date_and_boolean_filters():
    df, t = sales()
    assert len(apply_filters(df, t, [f("Date", ">=", "2022-04-01")])) == 4
    assert len(apply_filters(df, t, [f("Flag", "==", "true")])) == 4
    assert len(apply_filters(df, t, [f("Flag", "!=", "yes")])) == 4


def test_missing_values_never_match():
    df, t = sales()          # the row with a missing Sales value must not appear in either filter
    assert len(apply_filters(df, t, [f("Sales", ">=", "0")])) == 7
    assert len(apply_filters(df, t, [f("Sales", "!=", "100")])) == 5


def test_multi_select_and_range_filters():
    df, t = sales()
    assert len(apply_filters(df, t, [{"column": "Region", "values": ["A", "C"]}])) == 5
    assert len(apply_filters(df, t, [{"column": "Region", "values": []}])) == 8        # nothing picked
    assert len(apply_filters(df, t, [{"column": "Year", "values": [2021]}])) == 3
    assert len(apply_filters(df, t, [{"column": "Sales", "min": 100, "max": 200}])) == 4
    assert len(apply_filters(df, t, [{"column": "Sales", "min": 200}])) == 2
    assert len(apply_filters(df, t, [{"column": "Date", "min": "2022-01-01", "max": "2022-04-30"}])) == 2


def test_no_filters_and_empty_filter_rows():
    df, t = sales()
    assert len(apply_filters(df, t, None)) == 8
    assert len(apply_filters(df, t, [])) == 8
    assert len(apply_filters(df, t, [{"column": "Region"}])) == 8       # a half-filled row does nothing


def test_filters_do_not_change_the_input():
    df, t = sales()
    before = df.copy()
    apply_filters(df, t, [f("Year", ">=", "2022")])
    pd.testing.assert_frame_equal(df, before)


@pytest.mark.parametrize("bad", [
    f("Nope", "==", "1"), f("Year", "~", "1"), f("Year", ">", "abc"), f("Region", ">", "A"),
    f("Flag", "<", "true"), f("Flag", "==", "maybe"), f("Date", ">=", "not a date"), f("Year", "==", ""),
    {"column": "Region", "values": "A"}, {"column": "Region", "min": 1}, "not a dict",
])
def test_bad_filters_raise_friendly_error(bad):
    df, t = sales()
    with pytest.raises(DataError):
        apply_filters(df, t, [bad])


def test_filters_must_be_a_list():
    df, t = sales()
    with pytest.raises(DataError):
        apply_filters(df, t, "Year > 2020")


# ---- aggregation --------------------------------------------------------------------
def values(table, category):
    return dict(zip(table[category], table["value"]))


def test_each_aggregation_per_group():
    df, t = sales()
    assert values(aggregate(df, t, "Region", "Sales", "sum"), "Region") == {"A": 400, "B": 250, "C": 300}
    assert values(aggregate(df, t, "Region", "Sales", "count"), "Region") == {"A": 3, "B": 3, "C": 1}
    assert values(aggregate(df, t, "Region", "Sales", "min"), "Region") == {"A": 100, "B": 50, "C": 300}
    assert values(aggregate(df, t, "Region", "Sales", "max"), "Region") == {"A": 200, "B": 150, "C": 300}
    mean = values(aggregate(df, t, "Region", "Sales", "mean"), "Region")
    assert mean["A"] == pytest.approx(400 / 3) and mean["B"] == pytest.approx(250 / 3) and mean["C"] == 300


def test_count_rows_without_a_value_column():
    df, t = sales()
    assert values(aggregate(df, t, "Region", None, "count"), "Region") == {"A": 3, "B": 3, "C": 2}


def test_aggregate_after_filter_changes_the_numbers():
    df, t = sales()
    recent = apply_filters(df, t, [f("Year", ">=", "2022")])
    assert values(aggregate(recent, t, "Region", "Sales", "sum"), "Region") == {"A": 300, "B": 200, "C": 300}


def test_rows_with_missing_group_label_are_left_out():
    df, t = sales()
    df = df.copy()
    df.loc[0, "Region"] = None
    assert values(aggregate(df, t, "Region", "Sales", "sum"), "Region") == {"A": 300, "B": 250, "C": 300}


def test_color_by_gives_one_row_per_group_pair():
    df, t = sales()
    table = aggregate(df, t, "Region", "Sales", "sum", color="Flag")
    assert list(table.columns) == ["Region", "Flag", "value"]
    assert table["value"].sum() == 950


def test_aggregate_errors():
    df, t = sales()
    with pytest.raises(DataError):
        aggregate(df, t, "Region", "Region", "mean")          # mean of text
    with pytest.raises(DataError):
        aggregate(df, t, "Region", None, "sum")               # sum needs a value
    with pytest.raises(DataError):
        aggregate(df, t, "Nope", "Sales", "sum")
    with pytest.raises(DataError):
        aggregate(df, t, "Region", "Sales", "median")


def test_too_many_categories_is_a_message():
    df = pd.DataFrame({"id": [f"x{i}" for i in range(60)], "v": range(60)})
    with pytest.raises(DataError, match="more than the 50"):
        aggregate(df, {"id": "categorical", "v": "numeric"}, "id", "v", "sum")


def test_too_many_color_groups_is_a_message():
    df = pd.DataFrame({"g": ["a"] * 12, "c": [f"c{i}" for i in range(12)], "v": range(12)})
    with pytest.raises(DataError, match="up to 10"):
        aggregate(df, {"g": "categorical", "c": "categorical", "v": "numeric"}, "g", "v", "sum", color="c")


def test_group_with_only_missing_values_is_dropped():
    df = pd.DataFrame({"g": ["a", "a", "b"], "v": [1.0, 2.0, None]})
    table = aggregate(df, {"g": "categorical", "v": "numeric"}, "g", "v", "mean")
    assert values(table, "g") == {"a": 1.5}


# ---- KPIs -----------------------------------------------------------------------------
def test_kpis_numeric_column():
    df, t = sales()
    k = kpis(df, t, "Sales")
    s = df["Sales"].astype(float)
    assert k["records"] == 8 and k["count"] == 7 and k["sum"] == 950
    assert k["mean"] == pytest.approx(s.mean()) and k["min"] == 50 and k["max"] == 300
    assert k["std"] == pytest.approx(s.std())


def test_kpis_follow_the_filtered_rows():
    df, t = sales()
    k = kpis(apply_filters(df, t, [f("Region", "==", "A")]), t, "Sales")
    assert k["records"] == 3 and k["sum"] == 400 and k["max"] == 200


def test_kpis_non_numeric_and_no_column():
    df, t = sales()
    k = kpis(df, t, "Region")
    assert k["count"] == 8 and k["sum"] is None and k["mean"] is None
    assert kpis(df, t)["records"] == 8 and kpis(df, t)["count"] is None


def test_kpis_edge_cases():
    df, t = sales()
    one = kpis(df.iloc[[0]], t, "Sales")
    assert one["sum"] == 100 and one["std"] is None                     # std needs 2 values
    empty = kpis(df.iloc[0:0], t, "Sales")
    assert empty["records"] == 0 and empty["count"] == 0 and empty["sum"] is None
    only_missing = kpis(df.iloc[[4]], t, "Sales")
    assert only_missing["records"] == 1 and only_missing["count"] == 0 and only_missing["mean"] is None
    with pytest.raises(DataError):
        kpis(df, t, "Nope")
