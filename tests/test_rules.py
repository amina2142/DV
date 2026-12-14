"""Tests for the rule-based parser (backend/nl_chart/rules.py). No web app or dataset needed."""
import pytest

from backend.nl_chart.rules import rule_based_parse
from backend.nl_chart.validator import validate_spec

# Same columns as the sales sample frame used in the other tests.
COLUMNS = {"Region": "categorical", "Year": "numeric", "Date": "datetime",
           "Sales": "numeric", "Qty": "numeric", "Flag": "boolean"}


def parse(text, columns=COLUMNS):
    return rule_based_parse(text, columns)


# ---- each documented sentence pattern ------------------------------------------------------------
def test_bar_with_average():
    assert parse("bar chart of average Sales by Region") == \
        {"chart": "bar", "category": "Region", "value": "Sales", "aggregation": "mean"}


def test_no_aggregation_word_means_sum():
    raw = parse("bar chart of Sales by Region")
    assert "aggregation" not in raw
    assert validate_spec(raw, COLUMNS)["spec"]["aggregation"] == "sum"      # the validator's default


def test_pie_is_case_insensitive_and_total_means_sum():
    assert parse("PIE CHART OF TOTAL sales BY region") == \
        {"chart": "pie", "category": "Region", "value": "Sales", "aggregation": "sum"}


def test_donut_is_a_pie():
    assert parse("donut chart of sum of Sales by Region")["chart"] == "pie"


def test_line_with_max():
    assert parse("line chart of max Qty by Date") == \
        {"chart": "line", "category": "Date", "value": "Qty", "aggregation": "max"}


@pytest.mark.parametrize("word,agg", [("minimum", "min"), ("lowest", "min"), ("highest", "max"),
                                      ("avg", "mean"), ("mean", "mean"), ("sum", "sum")])
def test_aggregation_words(word, agg):
    assert parse(f"bar chart of {word} Sales by Region")["aggregation"] == agg


def test_count_of_a_column():
    assert parse("bar chart of count of Sales by Region")["aggregation"] == "count"


def test_number_of_rows_has_no_value_column():
    raw = parse("bar chart of number of rows by Region")
    assert raw == {"chart": "bar", "category": "Region", "aggregation": "count"}
    assert validate_spec(raw, COLUMNS)["ok"]


def test_histogram():
    assert parse("histogram of sales") == {"chart": "histogram", "value": "Sales"}


def test_scatter_puts_x_in_category_and_y_in_value():
    assert parse("scatter of Qty vs Sales") == {"chart": "scatter", "category": "Sales", "value": "Qty"}
    assert parse("scatter plot of Qty versus Sales")["category"] == "Sales"


def test_box_plot_with_and_without_group():
    assert parse("box plot of Sales by Region") == {"chart": "box", "category": "Region", "value": "Sales"}
    assert parse("box plot of Sales") == {"chart": "box", "value": "Sales"}


def test_heatmap():
    assert parse("correlation heatmap") == {"chart": "heatmap"}
    assert parse("heatmap") == {"chart": "heatmap"}


def test_polite_start_and_end_punctuation():
    assert parse("Please show me a bar chart of average Sales by Region?") == \
        {"chart": "bar", "category": "Region", "value": "Sales", "aggregation": "mean"}


def test_per_works_like_by():
    assert parse("bar chart of Sales per Region")["category"] == "Region"


# ---- filters are ignored in standard mode ------------------------------------------------------------------
def test_where_clause_is_ignored():
    assert parse("bar chart of Sales by Region where Year >= 2022") == parse("bar chart of Sales by Region")
    checked = validate_spec(parse("bar chart of Sales by Region where Year >= 2022"), COLUMNS)
    assert checked["ok"] and checked["spec"]["filters"] == []
    assert "where" not in checked["sentence"]            # the user can see no filter was applied


# ---- column names ---------------------------------------------------------------------------------------------
def test_names_with_spaces_and_underscores():
    cols = {"Sales Amount": "numeric", "Region_Name": "categorical"}
    assert parse("bar chart of total sales amount by region name", cols) == \
        {"chart": "bar", "category": "Region_Name", "value": "Sales Amount", "aggregation": "sum"}
    assert parse("histogram of Sales_Amount", cols)["value"] == "Sales Amount"


def test_column_name_that_starts_with_an_aggregation_word():
    cols = {"Total Sales": "numeric", "Region": "categorical"}
    assert parse("bar chart of Total Sales by Region", cols) == \
        {"chart": "bar", "category": "Region", "value": "Total Sales"}


def test_quotes_around_names_are_removed():
    assert parse("bar chart of 'Sales' by \"Region\"")["value"] == "Sales"


def test_unknown_name_is_passed_on_unchanged_for_a_did_you_mean():
    raw = parse("bar chart of Sale by Region")
    assert raw["value"] == "Sale"                         # NOT silently replaced by "Sales"
    checked = validate_spec(raw, COLUMNS)
    assert not checked["ok"] and checked["suggestion"] == "Sales" and "Did you mean 'Sales'" in checked["message"]


def test_two_columns_with_the_same_normalised_name_are_not_guessed():
    cols = {"Sales": "numeric", "sales": "numeric", "Region": "categorical"}
    assert parse("bar chart of sales by Region", cols)["value"] == "sales"      # as typed, nothing chosen
    assert validate_spec(parse("bar chart of SALES by Region", cols), cols)["ok"] is False


# ---- what it does not understand -----------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["", "   ", "hello there", "what is the weather today",
                                  "sales by region", "linear regression of Sales", "barchart"])
def test_no_chart_word_gives_none(text):
    assert parse(text) is None


def test_a_chart_word_without_columns_gives_a_spec_the_validator_explains():
    for text, fragment in [("bar chart of", "category"), ("histogram", "numeric column"),
                           ("pie chart of Sales", "category"), ("scatter of Sales", "two numeric")]:
        checked = validate_spec(parse(text), COLUMNS)
        assert not checked["ok"] and fragment in checked["message"]


def test_wrong_column_types_are_rejected_by_the_validator():
    checked = validate_spec(parse("pie chart of Sales by Year"), COLUMNS)     # numeric category
    assert not checked["ok"] and "categorical" in checked["message"]
    checked = validate_spec(parse("bar chart of average Region by Flag"), COLUMNS)  # mean of text
    assert not checked["ok"] and "numeric" in checked["message"]


# ---- it never raises -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["bar chart of ((( by )))", "bar chart of by by by", "scatter of vs vs vs",
                                  "box plot of by", "bar chart of " + "x" * 5000, "bar chart of Sales by " + "é" * 300,
                                  "bar chart of [a-z]* by .*", "line\nchart\nof\nSales\nby\nDate", None, 42, ["bar"]])
def test_odd_input_never_raises(text):
    result = rule_based_parse(text, COLUMNS)
    assert result is None or isinstance(result, dict)
    validate_spec(result, COLUMNS)                        # and the validator never raises either


def test_bad_columns_argument_never_raises():
    assert rule_based_parse("histogram of Sales", None) == {"chart": "histogram", "value": "Sales"}
    assert rule_based_parse("histogram of Sales", {}) == {"chart": "histogram", "value": "Sales"}
