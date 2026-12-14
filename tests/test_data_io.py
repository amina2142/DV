"""Tests: loading files, type detection, table paging."""
import io

import pandas as pd
import pytest

from backend import cleaning, profiling
from backend.data_io import DataError
from backend.data_io import load_file, get_rows, convert_series, detect_type, prepare_types
from backend.data_store import DatasetStore
from tests.conftest import CSV


# ---- loader ---------------------------------------------------------------
def test_load_csv_comma():
    df, meta = load_file(CSV, "a.csv")
    assert df.shape == (9, 5) and meta["delimiter"] == ","


def test_load_csv_semicolon_with_decimal_comma():
    df, meta = load_file(b"a;b\n1,5;x\n2,5;y\n", "a.csv")
    assert meta["delimiter"] == ";" and df["a"].tolist() == [1.5, 2.5]


def test_load_csv_latin1():
    df, _ = load_file("name\ncafé\n".encode("latin-1"), "a.csv")
    assert df["name"][0] == "café"


def test_load_excel_first_sheet():
    buf = io.BytesIO()
    pd.DataFrame({"x": [1, 2], "y": ["a", "b"]}).to_excel(buf, index=False)
    df, meta = load_file(buf.getvalue(), "a.xlsx")
    assert df.shape == (2, 2) and meta["sheet"] == "Sheet1"


@pytest.mark.parametrize("content,name", [
    (b"", "a.csv"), (b"a,b\n", "a.csv"), (b"x", "a.pdf"), (b"not excel", "a.xlsx")])
def test_load_bad_files_raise_friendly_error(content, name):
    with pytest.raises(DataError):
        load_file(content, name)


def test_duplicate_and_blank_column_names_are_fixed():
    df, _ = load_file(b"a,a,\n1,2,3\n", "a.csv")
    assert list(df.columns) == ["a", "a.1", "column_3"]     # pandas renames the repeat itself


# ---- types ---------------------------------------------------------------
def test_detect_types():
    df, _ = load_file(CSV, "a.csv")
    _, types = prepare_types(df)
    assert types == {"id": "numeric", "category": "categorical", "date": "datetime",
                     "value": "numeric", "flag": "boolean"}


def test_month_names_are_not_dates_and_years_are_numbers():
    assert detect_type(pd.Series(["May", "June", "July"])) == "categorical"
    assert detect_type(pd.Series(["2020", "2021", "2022"])) == "numeric"


def test_convert_reports_invalid_values():
    out, invalid = convert_series(pd.Series(["1", "2", "oops"]), "numeric")
    assert invalid == 1 and out.isna().sum() == 1


def test_convert_unknown_type_raises():
    with pytest.raises(DataError):
        convert_series(pd.Series([1]), "banana")


# ---- table -------------------------------------------------------------------
def test_get_rows_search_sort_paging():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    df, t = s.cleaned, s.cleaned_types
    assert get_rows(df, t, search="c")["total"] == 2
    page = get_rows(df, t, page=2, page_size=4, sort="value", descending=True)
    assert page["pages"] == 3 and len(page["rows"]) == 4
    assert get_rows(df, t, page=99)["page"] == 1
    with pytest.raises(DataError):
        get_rows(df, t, sort="nope")


# ---- date detection must not mistake codes for dates -----------------------------------
@pytest.mark.parametrize("values", [["m1", "m2", "m1"], ["A1", "B2", "C3"], ["Q1", "Q2", "Q3"],
                                    ["v2", "v10", "v3"], ["1st", "2nd", "3rd"], ["P-01", "P-02", "P-03"],
                                    ["12:30", "13:45", "09:10"], ["May", "June", "July"]])
def test_codes_are_not_dates(values):
    assert detect_type(pd.Series(values)) == "categorical"


@pytest.mark.parametrize("values", [["2024-03-01", "2024-03-02"], ["01/03/2024", "15/03/2024"],
                                    ["1.3.2024", "2.3.2024"], ["2024-03", "2024-04"],
                                    ["12 Jan 2024", "13 Jan 2024"], ["Jan 12, 2024", "Feb 3, 2024"],
                                    ["2024-03-01 10:30:00", "2024-03-02 11:00:00"], ["2024-03-01T10:30:00"] * 2])
def test_real_dates_are_still_dates(values):
    assert detect_type(pd.Series(values)) == "datetime"
