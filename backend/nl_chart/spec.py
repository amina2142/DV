"""The shared chart spec: the single source of truth for allowed values.

Every part of the app (rule-based parser, Gemini schema, validator, chart
builder, report JSON) imports these lists, so nothing can drift apart.

A chart spec is a plain dict, for example:
    {"chart": "bar", "category": "Region", "value": "Sales",
     "aggregation": "mean",
     "filters": [{"column": "Year", "op": ">=", "value": "2022"}],
     "title": "Average Sales by Region",   # optional, set by the builder only
     "color": "#5E9BE0"}                   # optional, set by the builder only
"""

ALLOWED_CHARTS = ["bar", "line", "pie", "scatter", "histogram", "box", "heatmap"]
ALLOWED_AGGS = ["sum", "mean", "count", "min", "max"]
ALLOWED_OPS = ["==", "!=", ">", "<", ">=", "<="]

# Fields the AI and the rule-based parser may produce.
CORE_FIELDS = ["chart", "category", "value", "aggregation", "filters"]
# Fields only the chart builder and loaded report files may set.
BUILDER_FIELDS = ["title", "color"]

# Column roles per chart type. For each role: "required", "optional" or "none".
# "cat_type" / "val_type" say which column kind is expected ("any" = no rule).
CHART_RULES = {
    "bar":       {"category": "required", "value": "required", "aggregation": "required",
                  "cat_type": "any",         "val_type": "numeric"},
    "line":      {"category": "required", "value": "required", "aggregation": "required",
                  "cat_type": "any",         "val_type": "numeric"},
    "pie":       {"category": "required", "value": "required", "aggregation": "required",
                  "cat_type": "categorical", "val_type": "numeric"},
    "scatter":   {"category": "required", "value": "required", "aggregation": "none",
                  "cat_type": "numeric",     "val_type": "numeric"},   # x and y
    "histogram": {"category": "none",     "value": "required", "aggregation": "none",
                  "cat_type": "any",         "val_type": "numeric"},
    "box":       {"category": "optional", "value": "required", "aggregation": "none",
                  "cat_type": "categorical", "val_type": "numeric"},
    "heatmap":   {"category": "none",     "value": "none",     "aggregation": "none",
                  "cat_type": "any",         "val_type": "any"},       # all numeric columns
}

DEFAULT_AGG = "sum"

# Column types used across the app (set by type detection in session 2).
COLUMN_TYPES = ["numeric", "categorical", "boolean", "datetime"]
