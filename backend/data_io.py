"""Data input and basics: load CSV/Excel, detect delimiter and column types,
convert types, and cut a DataFrame into pages of rows for the interface.

Also holds DataError (a problem the user can fix) and to_json_value, because every
other data module needs them.
"""
import io
import math
import os
import warnings

import numpy as np
import pandas as pd

# ======== Errors ========

class DataError(ValueError):
    """A problem with the data or a request (never a bug)."""


# ======== JSON-safe cells ========

def to_json_value(v):
    """Turn any pandas/numpy cell into something json can store (NaN becomes None)."""
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, pd.Timestamp):
        if v == v.normalize():
            return v.strftime("%Y-%m-%d")
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v)


# ======== Loading CSV / Excel files ========

MAX_BYTES = 50 * 1024 * 1024
ALLOWED = {".csv", ".tsv", ".txt", ".xlsx"}
DELIMITERS = [",", ";", "\t", "|"]


def load_file(content: bytes, filename: str):
    """Return (DataFrame, meta). Raises DataError with a friendly message."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED:
        raise DataError("Unsupported file type. Please upload a CSV or Excel (.xlsx) file.")
    if not content:
        raise DataError("The file is empty.")
    if len(content) > MAX_BYTES:
        raise DataError("The file is larger than 50 MB.")

    meta = {"name": filename, "size_bytes": len(content), "delimiter": None, "sheet": None}
    if ext == ".xlsx":
        df, meta["sheet"] = _read_excel(content)
    else:
        df, meta["delimiter"] = _read_csv(content)

    df = _tidy(df)
    if df.shape[1] == 0 or len(df) == 0:
        raise DataError("No data rows were found in the file.")
    return df, meta


def _read_excel(content):
    try:
        xls = pd.ExcelFile(io.BytesIO(content), engine="openpyxl")
        sheet = xls.sheet_names[0]          # first sheet only
        return pd.read_excel(xls, sheet_name=sheet), sheet
    except Exception:
        raise DataError("Could not read the Excel file. Is it a valid .xlsx file?")


def _read_csv(content):
    # Try UTF-8 first, then latin-1 (which accepts any byte).
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    delimiter = _guess_delimiter(text)
    try:
        df = pd.read_csv(io.StringIO(text), sep=delimiter)
        if delimiter == ";":
            # European files often use ';' with a decimal comma: keep the better reading.
            alt = pd.read_csv(io.StringIO(text), sep=delimiter, decimal=",")
            if alt.select_dtypes("number").shape[1] > df.select_dtypes("number").shape[1]:
                df = alt
    except (pd.errors.ParserError, pd.errors.EmptyDataError):
        raise DataError("Could not read the file as a table. Check that it is a valid CSV.")
    return df, delimiter


def _guess_delimiter(text):
    """The delimiter that appears most often in the first non-empty line."""
    for line in text.splitlines():
        if line.strip():
            counts = {d: line.count(d) for d in DELIMITERS}
            best = max(counts, key=counts.get)
            return best if counts[best] > 0 else ","
    return ","


def _tidy(df):
    """Drop empty rows and unnamed empty columns; make column names clean and unique."""
    df = df.dropna(how="all")
    keep = [c for c in df.columns
            if not (str(c).startswith("Unnamed:") and df[c].isna().all())]
    df = df[keep].copy()

    names, seen = [], set()
    for i, c in enumerate(df.columns):
        name = str(c).strip()
        if not name or name.startswith("Unnamed:"):
            name = f"column_{i + 1}"
        base, n = name, 2
        while name in seen:
            name = f"{base}_{n}"
            n += 1
        seen.add(name)
        names.append(name)
    df.columns = names
    return df.reset_index(drop=True)


# ======== Column types: detection and conversion ========

TYPES = ["numeric", "categorical", "boolean", "datetime"]
TRUE_WORDS = {"true", "yes", "y", "t"}
FALSE_WORDS = {"false", "no", "n", "f"}
DATE_SAMPLE = 200      # how many values are tested when guessing dates
DATE_SHARE = 0.9       # share of values that must parse as dates
PANDAS_2 = int(pd.__version__.split(".")[0]) >= 2


def _as_text(s):
    """Values as clean strings (2021.0 -> '2021'); missing values stay missing."""
    def fmt(v):
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v).strip()
    return s.map(fmt, na_action="ignore")


def _parse_dates(text):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if PANDAS_2:
            return pd.to_datetime(text, errors="coerce", format="mixed")
        return pd.to_datetime(text, errors="coerce")


# A value must LOOK like a date before we even try to parse it. Without this, short codes such
# as "m1" or "A3" are read as times or years by the parser and wrongly become dates.
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DATE_LOOKS = (r"(?i)^\s*(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}"        # 2024-03-01, 01/03/2024, 1.3.24
              r"|\d{4}[-/]\d{1,2}"                                 # 2024-03
              rf"|\d{{1,2}}\s+{_MONTH}\.?,?\s+\d{{2,4}}"           # 12 Jan 2024
              rf"|{_MONTH}\.?\s+\d{{1,2}},?\s+\d{{2,4}})")        # Jan 12, 2024


def _mostly_dates(text):
    sample = text.head(DATE_SAMPLE)
    if sample.str.contains(DATE_LOOKS, regex=True).mean() < DATE_SHARE:
        return False
    return _parse_dates(sample).notna().mean() >= DATE_SHARE


def detect_type(s):
    """Guess the type of one column."""
    if pd.api.types.is_bool_dtype(s):          # check bool before numeric (bool counts as numeric)
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "datetime"
    if pd.api.types.is_numeric_dtype(s):
        return "numeric"
    text = _as_text(s.dropna())
    if text.empty:
        return "categorical"
    if text.str.lower().isin(TRUE_WORDS | FALSE_WORDS).all():
        return "boolean"
    if pd.to_numeric(text, errors="coerce").notna().all():
        return "numeric"
    if _mostly_dates(text):
        return "datetime"
    return "categorical"


def convert_series(s, to):
    """Convert a column to a type. Returns (new_series, number_of_values_that_became_missing)."""
    if to not in TYPES:
        raise DataError(f"Unknown type '{to}'. Choose one of: {', '.join(TYPES)}.")

    if to == "numeric":
        if pd.api.types.is_bool_dtype(s):
            out = s.astype("Int64").astype(float)
        elif pd.api.types.is_numeric_dtype(s):
            out = s
        else:
            text = _as_text(s).replace({"True": "1", "False": "0"})
            out = pd.to_numeric(text, errors="coerce")
    elif to == "datetime":
        out = s if pd.api.types.is_datetime64_any_dtype(s) else _parse_dates(_as_text(s))
    elif to == "boolean":
        mapping = {w: True for w in TRUE_WORDS | {"1"}}
        mapping.update({w: False for w in FALSE_WORDS | {"0"}})
        out = _as_text(s).str.lower().map(mapping).astype("boolean")
    else:  # categorical
        out = s if s.dtype == object else _as_text(s)

    invalid = max(0, int(out.isna().sum() - s.isna().sum()))
    return out, invalid


def _already_right(s, t):
    if t == "numeric":
        return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
    if t == "boolean":
        return pd.api.types.is_bool_dtype(s)
    if t == "datetime":
        return pd.api.types.is_datetime64_any_dtype(s)
    return True


def prepare_types(df):
    """Detect every column's type and convert text columns to it. Returns (df, types)."""
    out = df.copy()
    types = {}
    for col in out.columns:
        t = detect_type(out[col])
        types[col] = t
        if not _already_right(out[col], t):
            out[col], _ = convert_series(out[col], t)
    return out, types


# ======== Table pages for the interface (search, sort, paging) ========

def rows_payload(df, types):
    """Columns (name + type) and rows as plain lists."""
    return {
        "columns": [{"name": c, "type": types.get(c, "categorical")} for c in df.columns],
        "rows": [[to_json_value(v) for v in row]
                 for row in df.itertuples(index=False, name=None)],
    }


def get_rows(df, types, page=1, page_size=50, sort=None, descending=False, search=""):
    page_size = max(1, min(int(page_size), 200))
    data = df

    if search and search.strip():
        q = search.strip()
        mask = pd.Series(False, index=data.index)
        for col in data.columns:
            mask |= data[col].astype("string").str.contains(q, case=False, regex=False, na=False)
        data = data[mask]

    if sort:
        if sort not in data.columns:
            raise DataError(f"Cannot sort: column '{sort}' does not exist.")
        try:
            data = data.sort_values(sort, ascending=not descending, na_position="last", kind="stable")
        except TypeError:   # mixed types: compare as text instead
            data = data.sort_values(sort, ascending=not descending, na_position="last",
                                    kind="stable", key=lambda s: s.astype(str))

    total = len(data)
    pages = max(1, math.ceil(total / page_size))
    page = min(max(1, int(page)), pages)
    chunk = data.iloc[(page - 1) * page_size: page * page_size]

    payload = rows_payload(chunk, types)
    payload.update({"total": total, "page": page, "pages": pages, "page_size": page_size})
    return payload
