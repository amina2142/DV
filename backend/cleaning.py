"""Cleaning operations. Each one takes (df, types, params) and returns
(new_df, new_types, description). The input DataFrame is never changed.

The description is written in neutral wording ("Fill 3 missing values ...") so the same
text works as the impact preview and as the change-log entry.
"""
import pandas as pd

from backend.data_io import DataError
from backend.data_io import rows_payload
from backend.data_io import TYPES, TRUE_WORDS, FALSE_WORDS, convert_series

FILL_STRATEGIES = ["mean", "median", "mode", "constant"]


def _need_column(df, name):
    if name not in df.columns:
        raise DataError(f"Column '{name}' does not exist.")


def _parse_constant(raw, col_type):
    """Turn the text the user typed into a value that fits the column type."""
    if raw is None or str(raw).strip() == "":
        raise DataError("Enter a value to fill with.")
    raw = str(raw).strip()
    if col_type == "numeric":
        try:
            return float(raw)
        except ValueError:
            raise DataError(f"'{raw}' is not a number.")
    if col_type == "boolean":
        if raw.lower() in TRUE_WORDS:
            return True
        if raw.lower() in FALSE_WORDS:
            return False
        raise DataError("Enter true or false.")
    if col_type == "datetime":
        value = pd.to_datetime(raw, errors="coerce")
        if pd.isna(value):
            raise DataError(f"'{raw}' is not a valid date.")
        return value
    return raw


def fill_missing(df, types, p):
    col, strategy = p.get("column"), p.get("strategy")
    _need_column(df, col)
    if strategy not in FILL_STRATEGIES:
        raise DataError("Choose how to fill the missing values.")
    s = df[col]
    # Check that the strategy fits the column first: that is the more useful message.
    if strategy in ("mean", "median") and types[col] != "numeric":
        raise DataError(f"'{strategy}' needs a numeric column, but '{col}' is {types[col]}.")
    n = int(s.isna().sum())
    if n == 0:
        raise DataError(f"There are no missing values in '{col}'.")
    if n == len(s):
        raise DataError(f"Every value in '{col}' is missing, so there is nothing to base a fill on.")

    if strategy in ("mean", "median"):
        fill = s.mean() if strategy == "mean" else s.median()
        label = f"{strategy} ({fill:.4g})"
    elif strategy == "mode":
        fill = s.mode(dropna=True).iloc[0]
        label = f"most frequent value ({fill})"
    else:
        fill = _parse_constant(p.get("value"), types[col])
        label = f"'{fill}'"

    out = df.copy()
    out[col] = s.fillna(fill)
    return out, dict(types), f"Fill {n} missing value{'s' if n != 1 else ''} in '{col}' with {label}"


def drop_missing(df, types, p):
    col = p.get("column")
    if col == "*":
        mask, where = df.isna().any(axis=1), "any column"
    else:
        _need_column(df, col)
        mask, where = df[col].isna(), f"'{col}'"
    n = int(mask.sum())
    if n == 0:
        raise DataError("There are no rows with missing values there.")
    if n == len(df):
        raise DataError("This would remove every row. Choose a fill strategy instead.")
    out = df[~mask].reset_index(drop=True)
    return out, dict(types), f"Drop {n} row{'s' if n != 1 else ''} with missing values in {where}"


def remove_duplicates(df, types, p):
    dup = df.duplicated(keep="first")
    n = int(dup.sum())
    if n == 0:
        raise DataError("No duplicate rows found.")
    out = df[~dup].reset_index(drop=True)
    return out, dict(types), f"Remove {n} duplicate row{'s' if n != 1 else ''} (the first copy is kept)"


def convert_type(df, types, p):
    col, to = p.get("column"), p.get("to")
    _need_column(df, col)
    if to not in TYPES:
        raise DataError("Choose a type to convert to.")
    if types[col] == to:
        raise DataError(f"'{col}' is already {to}.")
    new, invalid = convert_series(df[col], to)
    out = df.copy()
    out[col] = new
    new_types = dict(types)
    new_types[col] = to
    text = f"Convert '{col}' from {types[col]} to {to}"
    if invalid:
        text += f" ({invalid} value{'s' if invalid != 1 else ''} cannot be converted and become missing)"
    return out, new_types, text


def rename_column(df, types, p):
    col, new = p.get("column"), str(p.get("new_name") or "").strip()
    _need_column(df, col)
    if not new:
        raise DataError("Enter a new name.")
    if new == col:
        raise DataError("The new name is the same as the old one.")
    if new in df.columns:
        raise DataError(f"A column called '{new}' already exists.")
    out = df.rename(columns={col: new})
    new_types = {(new if c == col else c): t for c, t in types.items()}
    return out, new_types, f"Rename '{col}' to '{new}'"


OPS = {
    "fill_missing": fill_missing,
    "drop_missing": drop_missing,
    "remove_duplicates": remove_duplicates,
    "convert_type": convert_type,
    "rename_column": rename_column,
}


def apply_op(df, types, op, params):
    if op not in OPS:
        raise DataError(f"Unknown cleaning step '{op}'.")
    if not isinstance(params, dict):
        raise DataError("Invalid settings for this step.")
    return OPS[op](df, types, params)


def duplicate_info(df, types, sample_size=5):
    """How many exact duplicate rows there are, plus a few examples."""
    dup = df.duplicated(keep="first")
    return {"count": int(dup.sum()), "sample": rows_payload(df[dup].head(sample_size), types)}