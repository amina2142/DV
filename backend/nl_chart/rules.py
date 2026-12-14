"""Standard (offline) interpreter for text-to-chart: a small rule-based parser.

rule_based_parse(text, columns) turns a sentence into a RAW chart spec, or returns None when
no chart word is found. It does not check the spec: validator.validate_spec does that.

Sentence patterns (case does not matter):
    <chart> of [<aggregation word>] <value> by <category>     bar, line, pie / donut
    histogram of <column>
    scatter of <y> vs <x>
    box plot of <value> [by <category>]
    correlation heatmap

Rules that keep it simple and safe:
  * Aggregation words: total / sum, average / mean / avg, count / number of, min / minimum / lowest,
    max / maximum / highest. If none is given the validator uses sum.
  * A column is found by its name, ignoring case and treating spaces, "_" and "-" as the same.
    A name that is not found is passed on unchanged, so the validator can say "Did you mean ...?".
    A close name is NEVER silently replaced.
  * A trailing "where ..." clause is cut off and ignored (filters are an AI-mode feature).
    The sentence shown back to the user then has no filter, so they can see none was applied.
"""
import re

# Aggregation phrases, longest first so "number of" is tried before shorter words.
AGG_PHRASES = [("number of", "count"), ("count of", "count"), ("count", "count"),
               ("total", "sum"), ("sum of", "sum"), ("sum", "sum"),
               ("average", "mean"), ("mean", "mean"), ("avg", "mean"),
               ("minimum", "min"), ("min", "min"), ("lowest", "min"),
               ("maximum", "max"), ("max", "max"), ("highest", "max")]
ROW_WORDS = {"rows", "records", "entries", "items"}      # "number of rows" counts rows, no value column

CHART_OF = {"correlationheatmap": "heatmap", "heatmap": "heatmap", "correlation": "heatmap",
            "boxplot": "box", "box": "box", "bar": "bar", "line": "line", "pie": "pie",
            "donut": "pie", "doughnut": "pie", "scatter": "scatter", "histogram": "histogram"}

# Optional polite start ("show me a ..."), then the chart word, then the rest of the sentence.
_HEAD = re.compile(
    r"^\s*(?:(?:please\s+)?(?:show|make|create|draw|plot|build|give)(?:\s+me)?\s+)?"
    r"(?:(?:an?|the)\s+)?"
    r"(?P<chart>correlation\s+heat\s*map|heat\s*map|correlation|box\s*plot|box|bar|line|pie|donut|doughnut|scatter|histogram)"
    r"(?:\s+(?:chart|graph|plot|diagram))?"
    r"\b(?P<rest>.*)$", re.I | re.S)
_BY = r"\s+(?:by|per)\s+"
_VS = r"\s+(?:vs\.?|versus|against)\s+"


# ---- columns --------------------------------------------------------------------------------
def _norm(name):
    """'Sales_Amount', 'sales amount' and 'Sales-Amount' all become 'sales amount'."""
    return re.sub(r"[\s_\-]+", " ", str(name).strip().lower())


def _lookup(columns):
    """{normalised name: real name}. Two columns with the same normalised name are left out
    (guessing between them would be a silent substitution)."""
    groups = {}
    for name in columns:
        groups.setdefault(_norm(name), []).append(name)
    return {key: names[0] for key, names in groups.items() if len(names) == 1}


def _clean_name(text):
    """Remove spaces, quotes and end punctuation around a name."""
    return text.strip().strip(" \t\n.,;:!?\"'`")


def _column(text, lookup):
    """(name, found). An unknown name comes back as typed, so the validator can suggest a fix."""
    text = _clean_name(text)
    real = lookup.get(_norm(text))
    return (real, True) if real else (text, False)


# ---- the measure: "[aggregation word] <value>" ----------------------------------------------------
def _measure(text, lookup):
    """Returns (aggregation or None, value column or None, value_found)."""
    text = _clean_name(text)
    real = lookup.get(_norm(text))
    if real:                                  # a column called e.g. "Total Sales" beats the word "total"
        return None, real, True
    for phrase, agg in AGG_PHRASES:
        m = re.match(rf"{re.escape(phrase)}(?:\s+of)?(?:\s+(?P<rest>.+))?$", text, re.I)
        if not m:
            continue
        rest = _clean_name(m.group("rest") or "")
        if not rest or (agg == "count" and rest.lower() in ROW_WORDS):
            return agg, None, True            # "count" / "number of rows": rows are counted
        value, found = _column(rest, lookup)
        return agg, value, found
    value, found = _column(text, lookup)
    return None, (value or None), found


def _split(body, pattern):
    """Every way to cut the sentence at the separator word: [(left, right), ...]."""
    return [(body[:m.start()], body[m.end():]) for m in re.finditer(pattern, body, re.I)]


# ---- one builder per chart family ---------------------------------------------------------------------
def _grouped(chart, body, lookup):
    """bar, line, pie: '<measure> by <category>'."""
    cuts = _split(body, _BY)
    if not cuts:                                           # no "by": the validator will ask for a category
        agg, value, _ = _measure(body, lookup)
        return _spec(chart, None, value, agg)
    best = None
    for left, right in cuts:
        agg, value, value_ok = _measure(left, lookup)
        category, cat_ok = _column(right, lookup)
        if best is None:
            best = (agg, value, category)
        if value_ok and cat_ok:
            best = (agg, value, category)                  # the first cut where both names exist wins
            break
    agg, value, category = best
    return _spec(chart, category, value, agg)


def _spec(chart, category, value, agg=None):
    spec = {"chart": chart}
    if category:
        spec["category"] = category
    if value:
        spec["value"] = value
    if agg:
        spec["aggregation"] = agg
    return spec


def _scatter(body, lookup):
    """'<y> vs <x>': x goes in category, y in value (the shared spec's roles for a scatter)."""
    cuts = _split(body, _VS)
    if not cuts:
        value, _ = _column(body, lookup) if body else (None, False)
        return _spec("scatter", None, value)
    best = None
    for left, right in cuts:
        y, y_ok = _column(left, lookup)
        x, x_ok = _column(right, lookup)
        if best is None or (y_ok and x_ok):
            best = (x, y)
        if y_ok and x_ok:
            break
    return _spec("scatter", best[0], best[1])


def _single(chart, body, lookup):
    """histogram: one column."""
    value, _ = _column(body, lookup) if body else (None, False)
    return _spec(chart, None, value)


def _box(body, lookup):
    """box plot of <value> [by <category>]."""
    cuts = _split(body, _BY)
    if not cuts:
        value, _ = _column(body, lookup) if body else (None, False)
        return _spec("box", None, value)
    best = None
    for left, right in cuts:
        value, v_ok = _column(left, lookup)
        category, c_ok = _column(right, lookup)
        if best is None or (v_ok and c_ok):
            best = (category, value)
        if v_ok and c_ok:
            break
    return _spec("box", best[0], best[1])


# ---- the public function --------------------------------------------------------------------------------
def rule_based_parse(text, columns):
    """Return a raw spec dict, or None if no chart word is found.

    text    : the sentence typed by the user
    columns : {column name: type} of the current dataset
    """
    if not isinstance(text, str):
        return None
    m = _HEAD.match(text)
    if not m:
        return None
    chart = CHART_OF[re.sub(r"\s+", "", m.group("chart").lower())]
    if chart == "heatmap":
        return {"chart": "heatmap"}

    body = m.group("rest").strip()
    body = re.sub(r"^(?:of|for)\s+", "", body, flags=re.I)             # "bar chart of ..." / "for ..."
    body = re.split(r"\s+where\s+", body, maxsplit=1, flags=re.I)[0]    # filters are ignored here
    body = _clean_name(body)
    lookup = _lookup(columns if isinstance(columns, dict) else {})

    if chart in ("bar", "line", "pie"):
        return _grouped(chart, body, lookup)
    if chart == "scatter":
        return _scatter(body, lookup)
    if chart == "histogram":
        return _single(chart, body, lookup)
    return _box(body, lookup)
