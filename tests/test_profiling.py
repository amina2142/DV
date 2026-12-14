"""Tests: data quality profile and column statistics."""
import io

import pandas as pd
import pytest

from backend import cleaning, profiling
from backend.data_io import DataError
from backend.data_io import load_file, get_rows, convert_series, detect_type, prepare_types
from backend.data_store import DatasetStore
from tests.conftest import CSV


# ---- profiling --------------------------------------------------------------
def test_profile_summary_and_warnings():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    p = profiling.profile(s.cleaned, s.cleaned_types)
    assert p["summary"] == {"rows": 9, "columns": 5, "missing_cells": 1,
                            "duplicate_rows": 1, "outlier_cells": 1}
    value = next(c for c in p["columns"] if c["name"] == "value")
    assert value["missing"] == 1 and value["outliers"] == 1
    assert "1 outlier" in value["warnings"]


def test_column_stats_numeric_and_categorical():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    num = profiling.column_stats(s.cleaned, s.cleaned_types, "value")
    assert num["count"] == 8 and num["max"] == 500 and sum(num["histogram"]["counts"]) == 8
    cat = profiling.column_stats(s.cleaned, s.cleaned_types, "category")
    assert cat["top"][0] == {"value": "A", "count": 4}
    with pytest.raises(DataError):
        profiling.column_stats(s.cleaned, s.cleaned_types, "nope")


