"""Tests: cleaning operations, change log, undo, original vs cleaned, export."""
import io

import pandas as pd
import pytest

from backend import cleaning, profiling
from backend.data_io import DataError
from backend.data_io import load_file, get_rows, convert_series, detect_type, prepare_types
from backend.data_store import DatasetStore
from tests.conftest import CSV


# ---- cleaning ---------------------------------------------------------------
def test_fill_missing_median_does_not_change_input():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    df, types = s.cleaned, s.cleaned_types
    out, _, text = cleaning.apply_op(df, types, "fill_missing", {"column": "value", "strategy": "median"})
    assert out["value"].isna().sum() == 0 and df["value"].isna().sum() == 1
    assert "Fill 1 missing value" in text


def test_fill_missing_errors():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    run = lambda p: cleaning.apply_op(s.cleaned, s.cleaned_types, "fill_missing", p)
    with pytest.raises(DataError):
        run({"column": "category", "strategy": "mean"})      # mean of text
    with pytest.raises(DataError):
        run({"column": "id", "strategy": "mean"})            # nothing missing
    with pytest.raises(DataError):
        run({"column": "value", "strategy": "constant", "value": "abc"})


def test_drop_missing_and_duplicates():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    out, _, _ = cleaning.apply_op(s.cleaned, s.cleaned_types, "drop_missing", {"column": "*"})
    assert len(out) == 8
    out, _, _ = cleaning.apply_op(s.cleaned, s.cleaned_types, "remove_duplicates", {})
    assert len(out) == 8
    assert cleaning.duplicate_info(s.cleaned, s.cleaned_types)["count"] == 1


def test_rename_errors_and_types_follow():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    _, types, _ = cleaning.apply_op(s.cleaned, s.cleaned_types, "rename_column",
                                    {"column": "value", "new_name": "amount"})
    assert types["amount"] == "numeric" and "value" not in types
    with pytest.raises(DataError):
        cleaning.apply_op(s.cleaned, s.cleaned_types, "rename_column",
                          {"column": "value", "new_name": "id"})


def test_unknown_operation():
    with pytest.raises(DataError):
        cleaning.apply_op(pd.DataFrame({"a": [1]}), {"a": "numeric"}, "explode", {})


# ---- store: original vs cleaned, log, undo -----------------------------------
def make_store():
    s = DatasetStore()
    s.load(CSV, "a.csv")
    return s


def test_original_is_never_changed_by_cleaning():
    s = make_store()
    s.apply("remove_duplicates", {})
    s.apply("fill_missing", {"column": "value", "strategy": "mean"})
    assert len(s.original) == 9 and s.original["value"].isna().sum() == 1
    assert len(s.cleaned) == 8 and s.cleaned["value"].isna().sum() == 0
    assert [e["id"] for e in s.log()] == [1, 2]


def test_undo_replays_remaining_steps():
    s = make_store()
    first = s.apply("remove_duplicates", {})
    s.apply("fill_missing", {"column": "value", "strategy": "median"})
    s.undo(first["id"])
    assert len(s.cleaned) == 9                       # duplicates are back
    assert s.cleaned["value"].isna().sum() == 0      # fill still applied
    assert len(s.log()) == 1


def test_undo_refused_when_later_step_depends_on_it():
    s = make_store()
    rename = s.apply("rename_column", {"column": "value", "new_name": "amount"})
    s.apply("fill_missing", {"column": "amount", "strategy": "median"})
    with pytest.raises(DataError):
        s.undo(rename["id"])
    assert len(s.log()) == 2 and "amount" in s.cleaned.columns   # nothing changed


def test_type_correction_changes_original_and_resets_cleaning():
    s = make_store()
    s.apply("remove_duplicates", {})
    result = s.set_original_type("id", "categorical")
    assert result["cleaning_reset"] and s.original_types["id"] == "categorical"
    assert s.log() == [] and len(s.cleaned) == 9


def test_failed_load_keeps_previous_dataset():
    s = make_store()
    with pytest.raises(DataError):
        s.load(b"", "bad.csv")
    assert s.loaded and s.meta["name"] == "a.csv"


def test_no_dataset_loaded():
    with pytest.raises(DataError):
        DatasetStore().view("cleaned")


def test_export_csv_roundtrip():
    s = make_store()
    s.apply("remove_duplicates", {})
    back = pd.read_csv(io.BytesIO(s.export_csv("cleaned")))
    assert len(back) == 8 and list(back.columns) == list(s.cleaned.columns)


