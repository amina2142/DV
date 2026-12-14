"""Spec to Plotly chart.

build_chart(df, types, spec, theme) is the ONE function that draws a chart. The chart builder,
text-to-chart and the report builder all call it with the shared chart spec.

The figure is plain Plotly JSON ({"data": [...], "layout": {...}}), exactly what Plotly.js
draws in the browser with Plotly.newPlot(div, fig.data, fig.layout). The Python plotly package
is not needed here (in Python you can still do go.Figure(result["figure"])).

Colors, fonts and backgrounds come from PyBI-design-spec.md. Problems the user can fix raise
DataError with a plain message; the caller shows it instead of a chart.
"""
import math

import pandas as pd

from backend.analytics import MAX_CATEGORIES, aggregate, apply_filters
from backend.data_io import DataError
from backend.nl_chart.validator import HEX_COLOR, agg_label, validate_spec

T10 = ["#5E9BE0", "#FF9220", "#F95A64", "#5FD0C8", "#6CC25F",
       "#FFD84D", "#CC8DBF", "#FFA8B5", "#9C755F", "#BAB0AC"]
ACCENT = "#5E9BE0"
BODY_FONT = "Poppins, system-ui, sans-serif"
TITLE_FONT = "Gambetta, 'Source Serif 4', Georgia, serif"
THEMES = {   # same tokens as the CSS
    "dark": {"card": "#1E1E1E", "text": "#FFFFFF", "muted": "#979797", "grid": "#505050"},
    "light": {"card": "#FFFFFF", "text": "#111111", "muted": "#505050", "grid": "#979797"},
}
MAX_POINTS = 5000        # scatter plots show at most this many points (a random, repeatable sample)


def _rgba(hex_color, alpha):
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def _plain(v):
    """A value Plotly.js can read: numbers stay numbers, missing becomes None, dates become text."""
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d") if v == v.normalize() else v.strftime("%Y-%m-%d %H:%M:%S")
    if hasattr(v, "item"):
        v = v.item()
    return v


def _list(series):
    return [_plain(v) for v in series]


def _label(v):
    """One category label as text (dates formatted, 2021.0 shown as 2021)."""
    p = _plain(v)
    if p is None:
        return "(missing)"
    return str(int(p)) if isinstance(p, float) and p.is_integer() else str(p)


def _labels(series):
    return [_label(v) for v in series]


def _color_by(spec):
    """The color-by column (color is a hex code or a column name; only a column name counts here)."""
    c = spec.get("color")
    return None if (c is None or HEX_COLOR.match(c)) else c


def _single_color(spec):
    c = spec.get("color")
    return c if c and HEX_COLOR.match(c) else ACCENT


def _note_missing(notes, count, what):
    if count:
        notes.append(f"{count} row{'s' if count != 1 else ''} with a missing {what} left out.")


# ---- one drawing function per chart type ------------------------------------------------
def _bar_or_line(data, types, spec, notes):
    chart, cat, val, agg = spec["chart"], spec["category"], spec.get("value"), spec["aggregation"]
    color_col = _color_by(spec)
    limit = MAX_CATEGORIES if (chart == "bar" or types[cat] in ("categorical", "boolean")) else None
    table = aggregate(data, types, cat, val, agg, color_col, max_groups=limit)
    keys = [cat] + ([color_col] if color_col else [])
    _note_missing(notes, int(data[keys].isna().any(axis=1).sum()), "group label")

    if chart == "bar" and not color_col:
        table = table.sort_values("value", ascending=False, kind="stable")   # biggest first
    is_date = types[cat] == "datetime"
    x_of = (lambda s: _list(s)) if (chart == "line" and types[cat] in ("datetime", "numeric")) else _labels

    groups = [(None, table)] if not color_col else [(g, t) for g, t in table.groupby(color_col, sort=True)]
    traces = []
    for g, t in groups:
        trace = {"type": "bar" if chart == "bar" else "scatter", "x": x_of(t[cat]), "y": _list(t["value"]),
                 "name": str(g) if g is not None else agg_label(agg, val)}
        if chart == "line":
            trace["mode"] = "lines+markers"
        if g is None:
            c = _single_color(spec)
            if chart == "bar":
                trace["marker"] = {"color": c}
            else:
                trace.update(line={"color": c}, marker={"color": c})
        traces.append(trace)

    x_type = "category" if chart == "bar" else ("date" if is_date else "linear" if types[cat] == "numeric" else "category")
    layout = {"xaxis": {"title": {"text": cat}, "type": x_type},
              "yaxis": {"title": {"text": agg_label(agg, val)}}, "showlegend": bool(color_col)}
    if chart == "bar":
        layout["barmode"] = "group"
    return traces, layout


def _pie(data, types, spec, notes):
    cat, val, agg = spec["category"], spec.get("value"), spec["aggregation"]
    table = aggregate(data, types, cat, val, agg, None, max_groups=MAX_CATEGORIES)
    _note_missing(notes, int(data[cat].isna().sum()), "group label")
    if (table["value"] < 0).any():
        raise DataError("A pie chart cannot show negative values. Choose another aggregation or a bar chart.")
    if table["value"].sum() == 0:
        raise DataError("All values are zero, so there is nothing to show in a pie chart.")
    table = table.sort_values("value", ascending=False, kind="stable")
    colors = [T10[i % len(T10)] for i in range(len(table))]
    trace = {"type": "pie", "labels": _labels(table[cat]), "values": _list(table["value"]), "hole": 0.45,
             "sort": False, "textinfo": "percent", "marker": {"colors": colors}, "name": agg_label(agg, val)}
    return [trace], {"showlegend": True}


def _scatter(data, types, spec, notes):
    x, y = spec["category"], spec["value"]
    color_col = _color_by(spec)
    cols = [x, y] + ([color_col] if color_col else [])
    d = data[cols].dropna(subset=[x, y])
    _note_missing(notes, len(data) - len(d), "x or y value")
    if d.empty:
        raise DataError(f"There are no rows with both '{x}' and '{y}', so nothing can be drawn.")
    if len(d) > MAX_POINTS:
        notes.append(f"Showing a random sample of {MAX_POINTS:,} of {len(d):,} points.")
        d = d.sample(MAX_POINTS, random_state=0)
    if color_col:
        d = d.assign(**{color_col: d[color_col].astype(str).where(d[color_col].notna(), "(missing)")})
        if d[color_col].nunique() > 10:
            raise DataError(f"'{color_col}' has {d[color_col].nunique()} different values. "
                            "Colouring by a column works for up to 10.")
        parts = list(d.groupby(color_col, sort=True))
    else:
        parts = [(None, d)]
    traces = []
    for g, t in parts:
        trace = {"type": "scatter", "mode": "markers", "x": _list(t[x]), "y": _list(t[y]),
                 "name": str(g) if g is not None else f"{y} vs {x}", "marker": {"size": 7, "opacity": 0.75}}
        if g is None:
            trace["marker"]["color"] = _single_color(spec)
        traces.append(trace)
    return traces, {"xaxis": {"title": {"text": x}}, "yaxis": {"title": {"text": y}}, "showlegend": bool(color_col)}


def _histogram(data, types, spec, notes):
    val = spec["value"]
    x = data[val].dropna()
    _note_missing(notes, len(data) - len(x), f"'{val}' value")
    if x.empty:
        raise DataError(f"'{val}' has no values to draw.")
    trace = {"type": "histogram", "x": _list(x), "nbinsx": int(min(30, max(5, math.sqrt(len(x))))),
             "marker": {"color": _single_color(spec)}, "name": val}
    return [trace], {"xaxis": {"title": {"text": val}}, "yaxis": {"title": {"text": "Number of rows"}},
                     "showlegend": False, "bargap": 0.05}


def _box(data, types, spec, notes):
    val, cat = spec["value"], spec.get("category")
    d = data[[val] + ([cat] if cat else [])].dropna(subset=[val])
    _note_missing(notes, len(data) - len(d), f"'{val}' value")
    if d.empty:
        raise DataError(f"'{val}' has no values to draw.")
    if cat:
        n_missing_cat = int(d[cat].isna().sum())
        _note_missing(notes, n_missing_cat, "group label")
        d = d.dropna(subset=[cat])
        groups = list(d.groupby(cat, sort=True))
        if len(groups) > MAX_CATEGORIES:
            raise DataError(f"'{cat}' has {len(groups)} different values, more than the {MAX_CATEGORIES} "
                            "a box plot can show. Choose a column with fewer values or add a filter.")
    else:
        groups = [(None, d)]
    traces = []
    for i, (g, t) in enumerate(groups):
        color = spec.get("color") if spec.get("color") and HEX_COLOR.match(spec["color"]) else T10[i % len(T10)]
        traces.append({"type": "box", "y": _list(t[val]), "name": _label(g) if g is not None else val,
                       "boxpoints": "outliers", "marker": {"color": color}, "line": {"color": color}})
    layout = {"yaxis": {"title": {"text": val}}, "showlegend": False}
    if cat:
        layout["xaxis"] = {"title": {"text": cat}}
    return traces, layout


def _heatmap(data, types, spec, notes, colors=None):
    cols = [c for c in data.columns if types.get(c) == "numeric"][:30]
    if len(cols) < 2:
        raise DataError("A correlation heatmap needs at least two numeric columns.")
    corr = data[cols].astype(float).corr()
    if len(data) < 2 or corr.isna().all().all():
        raise DataError("There are not enough rows to calculate correlations.")
    notes.append("Each correlation uses the rows where both columns have a value.")
    if corr.isna().any().any():
        notes.append("Some cells are empty because a column is constant or has too few values.")
    trace = {"type": "heatmap", "x": cols, "y": cols, "z": [[_plain(v) for v in row] for row in corr.values],
             "zmin": -1, "zmax": 1, "texttemplate": "%{z:.2f}",
             "colorscale": [[0, "#F95A64"], [0.5, colors["grid"]], [1, ACCENT]],
             "hovertemplate": "%{y} vs %{x}: %{z:.2f}<extra></extra>", "colorbar": {"title": {"text": "r"}}}
    return [trace], {"yaxis": {"autorange": "reversed"}, "showlegend": False}


_DRAWERS = {"bar": _bar_or_line, "line": _bar_or_line, "pie": _pie, "scatter": _scatter,
            "histogram": _histogram, "box": _box}


# ---- the public function ----------------------------------------------------------------
def _layout(title, c, extra):
    grid = _rgba(c["grid"], 0.35)
    axis = {"gridcolor": grid, "zerolinecolor": grid, "linecolor": grid,
            "tickfont": {"color": c["muted"]}, "title": {"font": {"color": c["muted"]}}}
    layout = {
        "title": {"text": title, "font": {"family": TITLE_FONT, "size": 18, "color": c["text"]}, "x": 0.02},
        "font": {"family": BODY_FONT, "color": c["text"]},
        "paper_bgcolor": c["card"], "plot_bgcolor": c["card"], "colorway": T10,
        "legend": {"font": {"color": c["muted"]}},
        "margin": {"l": 64, "r": 24, "t": 56, "b": 56},
        "xaxis": dict(axis), "yaxis": dict(axis),
    }
    for key, value in extra.items():       # per-chart settings; axis dicts are merged, not replaced
        if key in ("xaxis", "yaxis"):
            merged = dict(layout[key])
            title_text = value.get("title", {}).get("text")
            merged.update({k: v for k, v in value.items() if k != "title"})
            if title_text:
                merged["title"] = {**merged["title"], "text": title_text}
            layout[key] = merged
        else:
            layout[key] = value
    return layout


def build_chart(df, types, spec, theme="dark"):
    """Draw one chart from a spec.

    df    : the DataFrame to draw (the cleaned data); it is never changed
    types : {column: type}
    spec  : the shared chart spec (it is validated here, so a bad spec gives a message, not a crash)
    theme : "dark" or "light"

    Returns {"figure": {...Plotly JSON...}, "title", "sentence", "rows_used", "notes": [text, ...]}
    where notes say what was left out or sampled. Raises DataError with a plain message.
    """
    check = validate_spec(spec, dict(types))
    if not check["ok"]:
        raise DataError(check["message"])
    spec = check["spec"]
    colors = THEMES.get(theme, THEMES["dark"])
    notes = []

    data = apply_filters(df, types, spec["filters"])
    if len(data) == 0:
        raise DataError("No rows match the filters, so there is nothing to draw.")

    if spec["chart"] == "heatmap":
        traces, extra = _heatmap(data, types, spec, notes, colors)
    else:
        traces, extra = _DRAWERS[spec["chart"]](data, types, spec, notes)
    title = spec.get("title") or check["sentence"]
    return {"figure": {"data": traces, "layout": _layout(title, colors, extra)},
            "title": title, "sentence": check["sentence"], "rows_used": int(len(data)), "notes": notes}
