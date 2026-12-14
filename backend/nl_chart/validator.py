"""Chart spec validator.

validate_spec(spec, columns) accepts ANYTHING (None, a string, a dict with missing or wrong
fields) and never raises. It returns:

    {"ok": True,  "spec": <cleaned spec>, "sentence": "Bar chart of average Sales by Region",
     "message": None, "suggestion": None}
    {"ok": False, "spec": None, "sentence": None,
     "message": "<one plain sentence>", "suggestion": "<column name or None>"}

`columns` is {column name: type} for the current dataset (types: numeric, categorical,
boolean, datetime). The allowed chart types, aggregations and operators come from spec.py,
so nothing drifts. Rules per chart are in the ROLES comment below (same table as the plan).
"""
import difflib
import logging
import re

from backend.analytics import coerce_value
from backend.data_io import DataError
from backend.nl_chart.spec import ALLOWED_AGGS, ALLOWED_CHARTS, ALLOWED_OPS

TYPES = ("numeric", "categorical", "boolean", "datetime")
MAX_FILTERS = 10
MAX_TITLE = 120
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")

# ROLES (what each chart needs). "x" = category, "y" = value.
#   bar, line : category (any type) + value (numeric) + aggregation (default sum).
#               With aggregation "count" the value may be left out (rows are counted).
#   pie       : category (categorical or boolean) + value (numeric) + aggregation (same rules)
#   scatter   : category = x (numeric), value = y (numeric), no aggregation
#   histogram : value (numeric) only
#   box       : value (numeric); category optional (categorical or boolean)
#   heatmap   : nothing; needs at least two numeric columns in the dataset
AGG_WORDS = {"sum": "total", "mean": "average", "min": "minimum", "max": "maximum", "count": "count of"}
CHART_NAMES = {"bar": "Bar chart", "line": "Line chart", "pie": "Pie chart", "scatter": "Scatter plot",
               "histogram": "Histogram", "box": "Box plot", "heatmap": "Correlation heatmap"}


def agg_label(agg, value):
    """'Average of Sales', or 'Number of rows' when counting rows."""
    if value is None:
        return "Number of rows"
    return {"sum": "Total", "mean": "Average", "min": "Minimum", "max": "Maximum",
            "count": "Count"}[agg] + f" of {value}"


def _fail(message, suggestion=None):
    return {"ok": False, "spec": None, "sentence": None, "message": message, "suggestion": suggestion}


class _Invalid(Exception):
    """Internal: carries the message (and an optional 'did you mean') up to validate_spec."""
    def __init__(self, message, suggestion=None):
        super().__init__(message)
        self.suggestion = suggestion


def _check_column(name, columns, label):
    if not isinstance(name, str) or not name:
        raise _Invalid(f"The {label} must be a column name.")
    if name not in columns:
        close = difflib.get_close_matches(name, list(columns), n=1, cutoff=0.6)
        if not close:      # same letters in another case also count as a typo
            close = [c for c in columns if c.lower() == name.lower()][:1]
        hint = f" Did you mean '{close[0]}'?" if close else ""
        raise _Invalid(f"I could not find a column called '{name}'.{hint}", close[0] if close else None)
    return name


def _need(col_type, allowed, chart, role, name, wanted):
    if col_type not in allowed:
        raise _Invalid(f"A {chart} needs {wanted} for the {role}, but '{name}' is {col_type}.")


def _clean_filters(raw, columns):
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise _Invalid("Filters must be a list.")
    if len(raw) > MAX_FILTERS:
        raise _Invalid(f"At most {MAX_FILTERS} filters are allowed.")
    out = []
    for f in raw:
        if not isinstance(f, dict):
            raise _Invalid("Each filter needs a column, an operator and a value.")
        col = _check_column(f.get("column"), columns, "filter column")
        op = f.get("op")
        if op not in ALLOWED_OPS:
            raise _Invalid(f"Filter operator must be one of: {', '.join(ALLOWED_OPS)}.")
        if columns[col] in ("categorical", "boolean") and op not in ("==", "!="):
            raise _Invalid(f"'{op}' cannot be used on {columns[col]} column '{col}'. Use == or !=.")
        value = f.get("value")
        if isinstance(value, (dict, list, tuple, set)):
            raise _Invalid(f"The filter value for '{col}' must be a single value.")
        try:
            coerce_value(value, columns[col], col)          # is the value usable for this column?
        except DataError as err:
            raise _Invalid(str(err))
        out.append({"column": col, "op": op, "value": str(value).strip()})
    return out


def _clean_color(color, chart, columns, spec_cols):
    """Valid hex or a usable color-by column, otherwise None (invalid values are ignored)."""
    if not isinstance(color, str) or chart in ("pie", "heatmap"):
        return None
    if HEX_COLOR.match(color):
        return color.upper()
    if color in columns and chart in ("bar", "line", "scatter") and columns[color] in ("categorical", "boolean") \
            and color not in spec_cols:
        return color
    return None


def _sentence(spec):
    chart, cat, val, agg = spec["chart"], spec.get("category"), spec.get("value"), spec.get("aggregation")
    name = CHART_NAMES[chart]
    if chart in ("bar", "line", "pie"):
        what = f"{AGG_WORDS[agg]} {val}" if val else "number of rows"
        text = f"{name} of {what} by {cat}"
    elif chart == "scatter":
        text = f"{name} of {val} vs {cat}"
    elif chart == "histogram":
        text = f"{name} of {val}"
    elif chart == "box":
        text = f"{name} of {val}" + (f" by {cat}" if cat else "")
    else:
        text = name
    if spec["filters"]:
        text += " where " + " and ".join(f"{f['column']} {f['op']} {f['value']}" for f in spec["filters"])
    return text


def _validate(spec, columns):
    if not isinstance(columns, dict) or not all(isinstance(k, str) and v in TYPES for k, v in columns.items()):
        raise _Invalid("No dataset is loaded.")
    if not isinstance(spec, dict):
        raise _Invalid("I could not understand that chart request.")
    chart = spec.get("chart")
    if not isinstance(chart, str) or chart.strip().lower() not in ALLOWED_CHARTS:
        raise _Invalid("The chart type must be one of: " + ", ".join(ALLOWED_CHARTS) + ".")
    chart = chart.strip().lower()
    clean = {"chart": chart}
    cat, val = spec.get("category"), spec.get("value")
    cat = None if cat in (None, "") else cat
    val = None if val in (None, "") else val

    if chart in ("bar", "line", "pie"):
        if cat is None:
            raise _Invalid(f"A {chart} chart needs a category column.")
        cat = _check_column(cat, columns, "category")
        agg = spec.get("aggregation") or "sum"                 # default is sum
        if agg not in ALLOWED_AGGS:
            raise _Invalid("The aggregation must be one of: " + ", ".join(ALLOWED_AGGS) + ".")
        if val is None and agg != "count":
            raise _Invalid(f"A {chart} chart needs a value column (or use the count aggregation).")
        if val is not None:
            val = _check_column(val, columns, "value")
            if agg != "count":
                _need(columns[val], ("numeric",), f"{chart} chart with '{agg}'", "value", val,
                      "a numeric column")
        if chart == "pie":
            _need(columns[cat], ("categorical", "boolean"), "pie chart", "category", cat, "a categorical column")
        clean.update(category=cat, aggregation=agg)
        if val is not None:
            clean["value"] = val
    elif chart == "scatter":
        if cat is None or val is None:
            raise _Invalid("A scatter plot needs two numeric columns: one for x and one for y.")
        cat, val = _check_column(cat, columns, "x column"), _check_column(val, columns, "y column")
        _need(columns[cat], ("numeric",), "scatter plot", "x axis", cat, "a numeric column")
        _need(columns[val], ("numeric",), "scatter plot", "y axis", val, "a numeric column")
        clean.update(category=cat, value=val)
    elif chart == "histogram":
        if val is None:
            raise _Invalid("A histogram needs a numeric column.")
        val = _check_column(val, columns, "histogram column")
        _need(columns[val], ("numeric",), "histogram", "column", val, "a numeric column")
        clean["value"] = val
    elif chart == "box":
        if val is None:
            raise _Invalid("A box plot needs a numeric column.")
        val = _check_column(val, columns, "box plot column")
        _need(columns[val], ("numeric",), "box plot", "column", val, "a numeric column")
        clean["value"] = val
        if cat is not None:
            cat = _check_column(cat, columns, "grouping column")
            _need(columns[cat], ("categorical", "boolean"), "box plot", "grouping", cat, "a categorical column")
            clean["category"] = cat
    else:  # heatmap
        if sum(1 for t in columns.values() if t == "numeric") < 2:
            raise _Invalid("A correlation heatmap needs at least two numeric columns.")

    clean["filters"] = _clean_filters(spec.get("filters"), columns)

    title = spec.get("title")
    if isinstance(title, str) and title.strip():                # an invalid title is ignored
        clean["title"] = title.strip()[:MAX_TITLE]
    color = _clean_color(spec.get("color"), chart, columns, {cat, val})
    if color:
        clean["color"] = color
    return clean


def validate_spec(spec, columns):
    """Check a chart spec against the dataset's columns. Never raises."""
    try:
        clean = _validate(spec, columns)
        return {"ok": True, "spec": clean, "sentence": _sentence(clean), "message": None, "suggestion": None}
    except _Invalid as err:
        return _fail(str(err), err.suggestion)
    except Exception as err:                                    # a bug must never become a server error
        logging.warning("validate_spec failed: %s", type(err).__name__)
        return _fail("This chart request is not valid.")
