"""Analytics engine: filters, aggregation and KPIs.

Everything here works on any DataFrame plus a {column: type} dictionary
(types are numeric, categorical, boolean, datetime), so nothing depends on column names.
Functions never change the DataFrame they receive. Problems the user can fix raise
DataError with a plain message.
"""
import operator
import warnings

import pandas as pd

from backend.data_io import DataError, FALSE_WORDS, TRUE_WORDS, to_json_value

MAX_CATEGORIES = 50       # a bar/pie/line with more groups than this is unreadable
MAX_COLOR_GROUPS = 10     # the chart palette has 10 colors
_OPS = {"==": operator.eq, "!=": operator.ne, ">": operator.gt,
        "<": operator.lt, ">=": operator.ge, "<=": operator.le}


# ---- filters -----------------------------------------------------------------
def coerce_value(raw, col_type, name=""):
    """Turn what the user (or the AI) typed into a value that fits the column type."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise DataError(f"Enter a value to filter '{name}'.")
    text = str(raw).strip()
    if col_type == "numeric":
        if isinstance(raw, bool):
            raise DataError(f"'{name}' is numeric, so the filter value must be a number.")
        try:
            return float(text)
        except ValueError:
            raise DataError(f"'{text}' is not a number (column '{name}' is numeric).")
    if col_type == "datetime":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            value = pd.to_datetime(text, errors="coerce")
        if pd.isna(value):
            raise DataError(f"'{text}' is not a valid date (column '{name}' is a date).")
        return value
    if col_type == "boolean":
        if text.lower() in TRUE_WORDS | {"1"}:
            return True
        if text.lower() in FALSE_WORDS | {"0"}:
            return False
        raise DataError(f"'{text}' is not true or false (column '{name}' is boolean).")
    return text


def _filter_mask(df, types, f):
    """True/False for every row. Rows with a missing value in the column never match."""
    if not isinstance(f, dict):
        raise DataError("Each filter must be a set of settings.")
    col = f.get("column")
    if col not in df.columns:
        raise DataError(f"Cannot filter: column '{col}' does not exist.")
    s, t = df[col], types[col]

    if "values" in f:                                   # multi-select (dashboard chips)
        values = f["values"]
        if not isinstance(values, (list, tuple, set)):
            raise DataError(f"The selected values for '{col}' must be a list.")
        if len(values) == 0:
            return None                                 # nothing selected = no restriction
        if t == "categorical":
            mask = s.astype(str).isin([str(v) for v in values])
        else:
            mask = s.isin([coerce_value(v, t, col) for v in values])
    elif f.get("min") is not None or f.get("max") is not None:      # range (sliders, dates)
        if t not in ("numeric", "datetime"):
            raise DataError(f"A range filter needs a numeric or date column, but '{col}' is {t}.")
        mask = pd.Series(True, index=s.index)
        if f.get("min") is not None:
            mask &= s >= coerce_value(f["min"], t, col)
        if f.get("max") is not None:
            mask &= s <= coerce_value(f["max"], t, col)
    elif "values" not in f and "op" in f:               # spec filter: {column, op, value}
        op = f["op"]
        if op not in _OPS:
            raise DataError(f"Unknown filter operator '{op}'. Use one of: {', '.join(_OPS)}.")
        if t in ("categorical", "boolean") and op not in ("==", "!="):
            raise DataError(f"'{op}' cannot be used on {t} column '{col}'. Use == or !=.")
        value = coerce_value(f.get("value"), t, col)
        mask = _OPS[op](s.astype(str) if t == "categorical" else s, value)
    else:
        return None                                     # an empty filter row: nothing to apply
    return mask.fillna(False).astype(bool) & s.notna()


def apply_filters(df, types, filters):
    """Rows that match ALL filters. Filter forms (one per dict):
         {"column", "op", "value"}   op is one of == != > < >= <=   (the shared chart spec)
         {"column", "values": [..]}  keep rows whose value is in the list (empty list = keep all)
         {"column", "min", "max"}    keep a numeric or date range (either end may be left out)
    """
    if not filters:
        return df
    if not isinstance(filters, (list, tuple)):
        raise DataError("Filters must be a list.")
    keep = pd.Series(True, index=df.index)
    for f in filters:
        mask = _filter_mask(df, types, f)
        if mask is not None:
            keep &= mask
    return df[keep]


# ---- aggregation ----------------------------------------------------------------
def aggregate(df, types, category, value, agg, color=None, max_groups=MAX_CATEGORIES):
    """One row per group with the aggregated number in a column called "value".

    Columns of the result: [category, (color,) "value"].
    value may be None when agg is "count" (then rows are counted).
    Rows with a missing group label are left out; groups with no value are dropped.
    """
    for name in (category, value, color):
        if name is not None and name not in df.columns:
            raise DataError(f"Column '{name}' does not exist.")
    if agg not in ("sum", "mean", "min", "max", "count"):
        raise DataError(f"Unknown aggregation '{agg}'.")
    if agg != "count":
        if value is None:
            raise DataError(f"'{agg}' needs a value column.")
        if types[value] != "numeric":
            raise DataError(f"'{agg}' needs a numeric column, but '{value}' is {types[value]}.")

    keys = [category] + ([color] if color else [])
    data = df.dropna(subset=keys)
    if data.empty:
        raise DataError("There is no data to draw (every group label is missing).")

    if agg == "count" and value is None:
        grouped = data.groupby(keys, sort=True).size()
    else:
        g = data.groupby(keys, sort=True)[value]
        if agg == "count":
            grouped = g.count()
        elif agg == "sum":
            grouped = g.sum(min_count=1)      # a group with no values is "no data", not 0
        else:
            grouped = getattr(g, agg)()
    table = grouped.rename("value").reset_index()
    if agg != "count":
        table = table.dropna(subset=["value"])
    if table.empty:
        raise DataError(f"Every value in '{value}' is missing, so nothing can be calculated.")

    if max_groups and table[category].nunique() > max_groups:
        raise DataError(f"'{category}' has {table[category].nunique()} different values, more than the "
                        f"{max_groups} a chart can show. Choose a column with fewer values or add a filter.")
    if color and table[color].nunique() > MAX_COLOR_GROUPS:
        raise DataError(f"'{color}' has {table[color].nunique()} different values. "
                        f"Colouring by a column works for up to {MAX_COLOR_GROUPS}.")
    return table


# ---- KPIs --------------------------------------------------------------------------
def kpis(df, types, column=None):
    """Summary indicators for a (filtered) DataFrame.

    "records" is the number of rows. For a numeric column the result also has
    count (values that are not missing), sum, mean, min, max and std; anything that
    cannot be calculated is None (for example std of a single value).
    """
    out = {"records": int(len(df)), "column": column, "count": None,
           "sum": None, "mean": None, "min": None, "max": None, "std": None}
    if column is None:
        return out
    if column not in df.columns:
        raise DataError(f"Column '{column}' does not exist.")
    s = df[column]
    out["count"] = int(s.notna().sum())
    if types[column] == "numeric" and out["count"] > 0:
        x = s.astype(float)
        out.update({"sum": to_json_value(x.sum()), "mean": to_json_value(x.mean()),
                    "min": to_json_value(x.min()), "max": to_json_value(x.max()),
                    "std": to_json_value(x.std()) if out["count"] > 1 else None})
    return out
