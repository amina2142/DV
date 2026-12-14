"""Dashboard logic: filter options, KPIs, filtered export and drawing the report.

Routes (routes_charts.py) stay thin and call these functions. Everything here works on any
DataFrame plus a {column: type} dictionary, so nothing depends on column names.

"Dashboard filters" are the filters set on the Dashboard page. They apply to the KPIs and to
every chart of the report, on top of the filters each chart spec has of its own. They use the
forms understood by analytics.apply_filters:
    {"column", "values": [...]}   multi-select (categorical and boolean columns)
    {"column", "min", "max"}      range (numeric and date columns)
"""
import json
import logging

import pandas as pd

from backend.analytics import apply_filters, kpis
from backend.charts import build_chart
from backend.data_io import DataError, to_json_value

MAX_OPTION_VALUES = 50     # the filter bar lists at most this many values per categorical column


# ---- filters -----------------------------------------------------------------
def parse_filters(text):
    """Filters sent in a URL (the CSV export link) arrive as JSON text."""
    if not text:
        return []
    try:
        filters = json.loads(text)
    except ValueError:
        raise DataError("The filters could not be read.")
    if not isinstance(filters, list):
        raise DataError("Filters must be a list.")
    return filters


def _prepare_filters(filters, types):
    """A date-only upper limit means 'up to the END of that day', not midnight at its start."""
    if not isinstance(filters, list):
        return filters                    # apply_filters gives the plain error message
    out = []
    for f in filters:
        if isinstance(f, dict) and isinstance(f.get("column"), str) and types.get(f["column"]) == "datetime":
            top = f.get("max")
            if isinstance(top, str) and len(top.strip()) == 10:
                f = {**f, "max": top.strip() + " 23:59:59"}
        out.append(f)
    return out


def filtered(df, types, filters):
    """The rows that match all dashboard filters (the DataFrame itself is not changed)."""
    return apply_filters(df, types, _prepare_filters(filters, types))


def filter_options(df, types):
    """What the filter controls need to know about each column (also the column list).

    One entry per column, in the order of the table:
      categorical: values (most frequent first, with counts), unique (how many in total)
      boolean    : values true / false with counts
      numeric    : min, max
      datetime   : min, max as YYYY-MM-DD text
    """
    out = []
    for name in df.columns:
        kind, s = types[name], df[name]
        info = {"name": name, "type": kind, "missing": int(s.isna().sum())}
        if kind == "categorical":
            counts = s.dropna().astype(str).value_counts()
            info["unique"] = int(len(counts))
            info["values"] = [{"value": str(v), "count": int(n)}
                              for v, n in counts.head(MAX_OPTION_VALUES).items()]
        elif kind == "boolean":
            flags = s.dropna().astype(bool)
            info["values"] = [{"value": "true", "label": "True", "count": int(flags.sum())},
                              {"value": "false", "label": "False", "count": int((~flags).sum())}]
        elif kind == "numeric":
            x = pd.to_numeric(s, errors="coerce").dropna()
            info["min"] = to_json_value(x.min()) if len(x) else None
            info["max"] = to_json_value(x.max()) if len(x) else None
        elif kind == "datetime":
            d = s.dropna()
            info["min"] = d.min().strftime("%Y-%m-%d") if len(d) else None
            info["max"] = d.max().strftime("%Y-%m-%d") if len(d) else None
        out.append(info)
    return out


# ---- KPIs and export ------------------------------------------------------------
def kpi_summary(df, types, column, filters):
    """count, sum, mean, min, max and std of one column over the filtered rows, plus
    "records" (filtered rows) and "total_records" (all rows), so the page can say 'X of Y'."""
    data = filtered(df, types, filters)
    out = kpis(data, types, column or None)
    out["total_records"] = int(len(df))
    return out


def filtered_csv(df, types, filters):
    """The filtered rows as CSV bytes (UTF-8 with BOM, so Excel reads accents correctly)."""
    return filtered(df, types, filters).to_csv(index=False).encode("utf-8-sig")


# ---- charts -------------------------------------------------------------------------
def draw_chart(df, types, spec, theme, filters):
    """One chart from a spec, drawn from the rows that match the dashboard filters."""
    return build_chart(filtered(df, types, filters), types, spec, theme)


def render_report(df, types, specs, filters, theme):
    """Draw every chart of the report. One chart failing never stops the others:
    it comes back as {"ok": False, "message": ...} so the page can show the reason."""
    data = filtered(df, types, filters)          # a bad dashboard filter is reported by the caller
    results = []
    for index, spec in enumerate(specs):
        try:
            chart = build_chart(data, types, spec, theme)
            results.append({"index": index, "ok": True, "spec": spec, "chart": chart})
        except DataError as err:
            results.append({"index": index, "ok": False, "spec": spec, "message": str(err)})
        except Exception as err:                 # a bug in one chart must not break the dashboard
            logging.warning("render_report failed: %s", type(err).__name__)
            results.append({"index": index, "ok": False, "spec": spec,
                            "message": "This chart could not be drawn."})
    return results
