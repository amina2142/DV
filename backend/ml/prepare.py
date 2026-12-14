"""Checks the model settings and turns the dataset into predictors X and a target y.

Every problem the user can fix raises DataError with a plain message. Nothing here fits a model,
so nothing here can leak information from the held-out rows: it only checks, converts types and
drops rows whose TARGET is missing. Missing predictor values are handled later, inside the
pipeline, which is fitted on the training rows only (train.py).
"""
import numbers

import numpy as np
import pandas as pd

from backend.data_io import DataError
from backend.ml.models import MODELS

# ---- limits (one place, so the messages and the tests agree) ------------------------------------
MIN_ROWS = 30              # rows with a target value needed to train AND test a model
MIN_CLASS_ROWS = 5         # every class needs at least this many rows
MAX_PREDICTORS = 50
MAX_CATEGORY_VALUES = 30   # a text predictor with more values is an ID or free text, not a category
MAX_SVC_ROWS = 10_000      # the SVC gets very slow beyond this many training rows
TEST_SIZE_RANGE = (0.1, 0.5)
DEFAULT_TEST_SIZE = 0.2
DEFAULT_SEED = 42
SPLITS = ("random", "chronological")


def _is_number(v):
    return isinstance(v, numbers.Real) and not isinstance(v, bool) and bool(np.isfinite(v))


def label_text(v):
    """A class label as text: True -> 'True', 2.0 -> '2', 'Yes' -> 'Yes'."""
    if isinstance(v, (bool, np.bool_)):
        return "True" if v else "False"
    if isinstance(v, (float, np.floating)) and float(v).is_integer():
        return str(int(v))
    return str(v)


# ---- the settings ----------------------------------------------------------------------------
def parse_config(config, df, types):
    """Check the settings against the dataset. Returns a clean copy; raises DataError otherwise."""
    if not isinstance(config, dict):
        raise DataError("The model settings are missing.")

    model = config.get("model")
    if not isinstance(model, str) or model not in MODELS:
        raise DataError("Choose a model: " + ", ".join(m["label"] for m in MODELS.values()) + ".")
    label, task = MODELS[model]["label"], MODELS[model]["task"]

    target = config.get("target")
    if not isinstance(target, str) or target not in df.columns:
        raise DataError("Choose the target column (the value to predict).")
    kind = types.get(target, "categorical")
    if task == "regression" and kind != "numeric":
        raise DataError(f"{label} predicts a number, but '{target}' is {kind}. Choose a numeric target, "
                        "or use a classification model (Logistic Regression, SVM or Naive Bayes).")
    if task == "classification" and kind == "datetime":
        raise DataError(f"A date column cannot be the target of {label}. Choose a yes/no style column.")

    predictors = config.get("predictors")
    if not isinstance(predictors, list) or not predictors or not all(isinstance(p, str) for p in predictors):
        raise DataError("Choose at least one predictor column.")
    if target in predictors:
        raise DataError(f"The target '{target}' cannot also be a predictor. Remove it from the predictors.")
    if len(set(predictors)) != len(predictors):
        raise DataError("Each predictor can only be chosen once.")
    missing = [p for p in predictors if p not in df.columns]
    if missing:
        raise DataError(f"Column '{missing[0]}' does not exist.")
    if len(predictors) > MAX_PREDICTORS:
        raise DataError(f"At most {MAX_PREDICTORS} predictors can be used at once ({len(predictors)} chosen).")

    seed = config.get("seed", DEFAULT_SEED)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**31:
        raise DataError("The random seed must be a whole number between 0 and 2,147,483,647.")

    test_size = config.get("test_size", DEFAULT_TEST_SIZE)
    low, high = TEST_SIZE_RANGE
    if not _is_number(test_size) or not low <= test_size <= high:
        raise DataError(f"The test share must be a number between {low:.0%} and {high:.0%} (for example 0.2).")

    split = config.get("split", "random")
    if split not in SPLITS:
        raise DataError("The split must be 'random' or 'chronological'.")
    time_column = None
    if split == "chronological":
        time_column = config.get("time_column")
        if not isinstance(time_column, str) or time_column not in df.columns:
            raise DataError("A chronological split needs a date column to order the rows. Choose one.")
        if types.get(time_column) != "datetime":
            raise DataError(f"'{time_column}' is not a date column, so it cannot order the rows. "
                            "Choose a date column or use a random split.")
        if time_column == target:
            raise DataError("The date column that orders the rows cannot also be the target.")

    positive = config.get("positive_class")
    if positive is not None and not isinstance(positive, (str, bool, int, float)):
        raise DataError("The positive class must be one of the values of the target.")
    positive = None if positive is None or task == "regression" else label_text(positive)

    return {"model": model, "task": task, "target": target, "predictors": list(predictors), "seed": seed,
            "test_size": float(test_size), "split": split, "time_column": time_column, "positive_class": positive}


# ---- the data ----------------------------------------------------------------------------------
def _predictor(series, kind):
    """One predictor as a clean column: numbers stay numbers (dates become days), the rest becomes text."""
    if kind == "numeric":
        return pd.to_numeric(series, errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan), "numeric"
    if kind == "datetime":
        days = (series - pd.Timestamp("1970-01-01")).dt.total_seconds() / 86400
        return days.astype(float), "numeric"
    text = series.map(lambda v: np.nan if pd.isna(v) else label_text(v)).astype(object)
    return text, "categorical"


def prepare_data(df, types, cfg):
    """Everything train.py needs. Raises DataError for a target or predictors that cannot be used.

    Returns a dict: d (rows kept), rows (their 1-based position in the dataset), X (predictors),
    numeric / categorical (predictor names by kind), y (0/1 for classification, numbers for
    regression), classes / positive / negative (classification), time (chronological split), notes, counts.
    """
    task, target, predictors = cfg["task"], cfg["target"], cfg["predictors"]
    d = df.reset_index(drop=True)
    rows = np.arange(1, len(d) + 1)
    notes, counts = [], {"rows_total": int(len(d))}

    # 1. rows without a target value cannot teach or test anything
    if task == "regression":
        y_raw = pd.to_numeric(d[target], errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan)
    else:
        y_raw = d[target]
    keep = y_raw.notna().to_numpy()
    counts["dropped_missing_target"] = int((~keep).sum())
    if counts["dropped_missing_target"]:
        notes.append(f"{counts['dropped_missing_target']} rows with no value for '{target}' were left out.")

    # 2. a chronological split also needs a date on every row
    if cfg["split"] == "chronological":
        has_date = d[cfg["time_column"]].notna().to_numpy()
        counts["dropped_missing_time"] = int((keep & ~has_date).sum())
        if counts["dropped_missing_time"]:
            notes.append(f"{counts['dropped_missing_time']} rows with no date in '{cfg['time_column']}' were left out.")
        keep = keep & has_date                  # (a new array: pandas hands out read-only ones)

    n = int(keep.sum())
    if n < MIN_ROWS:
        raise DataError(f"Only {n} rows can be used (a value for '{target}'" +
                        (" and a date" if cfg["split"] == "chronological" else "") +
                        f" is needed). At least {MIN_ROWS} rows are needed to train and test a model.")
    d, y_raw, rows = d[keep].reset_index(drop=True), y_raw[keep].reset_index(drop=True), rows[keep]
    counts["rows_used"] = n

    # 3. the target
    out = {"d": d, "rows": rows, "notes": notes, "counts": counts, "time": None}
    if task == "regression":
        if y_raw.nunique() < 2:
            raise DataError(f"'{target}' has the same value in every row, so there is nothing to predict.")
        out["y"] = y_raw.to_numpy()
    else:
        text = y_raw.map(label_text)
        classes = sorted(text.unique())
        if len(classes) < 2:
            raise DataError(f"'{target}' has only one value ('{classes[0]}'), so there is nothing to tell apart.")
        if len(classes) > 2:
            hint = (" It is a number with many values: use Linear Regression to predict it."
                    if types.get(target) == "numeric" and len(classes) > 10 else "")
            raise DataError(f"'{target}' has {len(classes)} different values, but these models separate exactly two "
                            f"classes (for example yes/no). Choose a column with two values or filter the data "
                            f"first.{hint}")
        sizes = text.value_counts()
        small = [c for c in classes if sizes[c] < MIN_CLASS_ROWS]
        if small:
            raise DataError(f"The class '{small[0]}' has only {sizes[small[0]]} rows. Every class needs at least "
                            f"{MIN_CLASS_ROWS} rows to train and test a model.")
        positive = cfg["positive_class"] if cfg["positive_class"] is not None else classes[-1]
        if positive not in classes:
            raise DataError(f"The positive class must be one of the values of '{target}': "
                            + ", ".join(f"'{c}'" for c in classes) + ".")
        negative = classes[0] if classes[1] == positive else classes[1]
        # "strata" does not depend on the positive class, so the same seed always gives the same split
        out.update(y=(text == positive).astype(int).to_numpy(), strata=(text == classes[1]).astype(int).to_numpy(),
                   classes=classes, positive=positive, negative=negative,
                   class_counts={c: int(sizes[c]) for c in classes})

    # 4. the predictors
    X, numeric, categorical, empty, too_many, constant, dates = {}, [], [], [], [], [], []
    for p in predictors:
        col, kind = _predictor(d[p], types.get(p, "categorical"))
        X[p] = col
        (numeric if kind == "numeric" else categorical).append(p)
        if types.get(p) == "datetime":
            dates.append(p)
        if col.isna().all():
            empty.append(p)
        elif col.nunique() < 2:
            constant.append(p)
        if kind == "categorical" and col.nunique() > MAX_CATEGORY_VALUES:
            too_many.append(p)
    if empty:
        raise DataError("These predictors have no values at all: " + ", ".join(f"'{p}'" for p in empty)
                        + ". Remove them from the predictors.")
    if too_many:
        raise DataError("These text columns have too many different values to be useful as predictors (more than "
                        f"{MAX_CATEGORY_VALUES}), they look like IDs or free text: "
                        + ", ".join(f"'{p}'" for p in too_many) + ". Remove them from the predictors.")
    if constant:
        notes.append("These predictors have the same value in every row, so they cannot help: "
                     + ", ".join(f"'{p}'" for p in constant) + ".")
    if dates:
        notes.append("Date predictors are used as a number of days: " + ", ".join(f"'{p}'" for p in dates) + ".")
    out.update(X=pd.DataFrame(X, columns=predictors), numeric=numeric, categorical=categorical)

    if cfg["split"] == "chronological":
        out["time"] = d[cfg["time_column"]].reset_index(drop=True)
    return out
