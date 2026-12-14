"""Data quality: summary numbers, a per-column quality table and column statistics."""
import numpy as np
import pandas as pd

from backend.data_io import DataError
from backend.data_io import to_json_value

HIGH_MISSING = 0.30     # warn when this share of a column is missing
IQR_FACTOR = 1.5        # standard outlier rule: beyond Q1 - 1.5*IQR or Q3 + 1.5*IQR


def outlier_mask(s):
    """True for numeric values outside the IQR fences (all False if the IQR is 0)."""
    x = s.astype(float)
    q1, q3 = x.quantile(0.25), x.quantile(0.75)
    iqr = q3 - q1
    if pd.isna(iqr) or iqr == 0:
        return pd.Series(False, index=s.index)
    return (x < q1 - IQR_FACTOR * iqr) | (x > q3 + IQR_FACTOR * iqr)


def summary(df, types):
    outliers = sum(int(outlier_mask(df[c]).sum()) for c in df.columns if types[c] == "numeric")
    return {
        "rows": int(len(df)),
        "columns": int(df.shape[1]),
        "missing_cells": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()),
        "outlier_cells": outliers,
    }


def column_table(df, types):
    n = len(df)
    out = []
    for col in df.columns:
        s, t = df[col], types[col]
        missing = int(s.isna().sum())
        unique = int(s.nunique(dropna=True))
        outliers = int(outlier_mask(s).sum()) if t == "numeric" else 0

        flags = []
        if n and missing == n:
            flags.append("All values missing")
        elif n and missing / n >= HIGH_MISSING:
            flags.append(f"{missing / n:.0%} missing")
        if missing < n and unique <= 1:
            flags.append("Constant column")
        if t == "categorical" and n >= 20 and unique > 0.5 * n:
            flags.append("Mostly unique values")
        if outliers:
            flags.append(f"{outliers} outlier{'s' if outliers != 1 else ''}")

        out.append({"name": col, "type": t, "missing": missing,
                    "missing_pct": round(100 * missing / n, 1) if n else 0.0,
                    "unique": unique, "outliers": outliers, "warnings": flags})
    return out


def profile(df, types):
    return {"summary": summary(df, types), "columns": column_table(df, types)}


def column_stats(df, types, col):
    """Statistics for one column, ready to draw (histogram, box plot, top values)."""
    if col not in df.columns:
        raise DataError(f"Column '{col}' does not exist.")
    s, t = df[col], types[col]
    base = {"column": col, "type": t, "count": int(s.notna().sum()), "missing": int(s.isna().sum())}
    x = s.dropna()

    if t == "numeric":
        x = x.astype(float)
        if x.empty:
            return base
        q1, med, q3 = (float(x.quantile(q)) for q in (0.25, 0.5, 0.75))
        iqr = q3 - q1
        inside = x[(x >= q1 - IQR_FACTOR * iqr) & (x <= q3 + IQR_FACTOR * iqr)]
        bins = int(min(20, max(5, np.sqrt(len(x)))))
        counts, edges = np.histogram(x, bins=bins)
        base.update({
            "mean": to_json_value(x.mean()), "std": to_json_value(x.std()),
            "min": to_json_value(x.min()), "q1": q1, "median": med, "q3": q3,
            "max": to_json_value(x.max()),
            "histogram": {"edges": [float(e) for e in edges], "counts": [int(c) for c in counts]},
            "box": {"low": float(inside.min()), "high": float(inside.max()),
                    "q1": q1, "median": med, "q3": q3,
                    "min": float(x.min()), "max": float(x.max()),
                    "outliers": int(len(x) - len(inside))},
        })
    elif t == "datetime":
        if not x.empty:
            base.update({"min": to_json_value(x.min()), "max": to_json_value(x.max())})
    elif t == "boolean":
        base.update({"true": int(x.astype(bool).sum()), "false": int((~x.astype(bool)).sum())})
    else:
        top = x.astype(str).value_counts().head(10)
        base.update({"unique": int(x.nunique()),
                     "top": [{"value": str(k), "count": int(v)} for k, v in top.items()]})
    return base
