"""Train and evaluate one model (the ONE function the routes call is run_experiment).

No leakage, by construction:
  1. the rows are split into training and held-out (test) rows FIRST;
  2. one scikit-learn Pipeline (fill missing values -> scale / one-hot encode -> model) is fitted on the
     training rows only, so medians, most-frequent values, scaling and categories never see a test row;
  3. every result number is measured on the held-out rows (training numbers are labelled "train_metrics").
"""
import logging
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.metrics import f1_score, make_scorer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from backend.data_io import DataError, to_json_value
from backend.ml import metrics as M
from backend.ml.models import MODELS
from backend.ml.prepare import MAX_SVC_ROWS, parse_config, prepare_data

MAX_PLOT_POINTS = 2000      # the actual-vs-predicted plot shows at most this many held-out rows
IMPORTANCE_REPEATS = 5
TOP_IMPORTANCE = 15


@dataclass
class Outcome:
    result: dict                 # JSON-safe: what the page shows
    predictions: pd.DataFrame    # the held-out rows with actual and predicted values (CSV export)
    pipeline: Pipeline           # the fitted pipeline (used by the tests; never sent to the browser)


# ---- the pipeline ----------------------------------------------------------------------------
def make_pipeline(model_id, numeric, categorical):
    """Preparation + model in ONE object, so fitting it can only ever use the rows it is given."""
    steps = []
    if numeric:
        steps.append(("numeric", Pipeline([("impute", SimpleImputer(strategy="median")),
                                           ("scale", StandardScaler())]), numeric))
    if categorical:
        steps.append(("categorical", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                                               ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]),
                      categorical))
    return Pipeline([("prep", ColumnTransformer(steps, remainder="drop")), ("model", MODELS[model_id]["build"]())])


# ---- the split -------------------------------------------------------------------------------------
def split_rows(prep, cfg):
    """Positions of the training rows and of the held-out rows."""
    n = len(prep["y"])
    classification = cfg["task"] == "classification"
    if cfg["split"] == "chronological":
        order = np.argsort(prep["time"].to_numpy(), kind="stable")          # oldest first
        n_test = min(max(1, round(n * cfg["test_size"])), n - 1)
        train, test = order[:n - n_test], order[n - n_test:]
    else:
        try:
            train, test = train_test_split(np.arange(n), test_size=cfg["test_size"], random_state=cfg["seed"],
                                           stratify=prep["strata"] if classification else None)
        except ValueError:
            raise DataError("The rows could not be split into training and test rows. Try another test share.")
    if classification:
        if len(np.unique(prep["y"][train])) < 2:
            raise DataError("The training rows contain only one class, so nothing can be learned. "
                            "Use a random split or choose different data.")
        if len(np.unique(prep["y"][test])) < 2:
            prep["notes"].append("The held-out rows contain only one class, so precision and recall are not very "
                                 "informative. A random split usually avoids this.")
    return train, test


# ---- results -----------------------------------------------------------------------------------------
def _fit(pipeline, X, y):
    """Fit and report whether the solver converged (a warning is not an error, but it is worth saying)."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        pipeline.fit(X, y)
    return not any(issubclass(w.category, ConvergenceWarning) for w in caught)


def _importance(pipeline, X_test, y_test, task, seed):
    """Score drop when each predictor is shuffled on the held-out rows (works for every model)."""
    # accuracy is blind to a rare class (always answering "False" scores 94%), so classification uses F1
    scoring = "r2" if task == "regression" else make_scorer(f1_score, pos_label=1, zero_division=0)
    found = permutation_importance(pipeline, X_test, y_test, scoring=scoring, n_repeats=IMPORTANCE_REPEATS,
                                   random_state=seed)
    order = np.argsort(-found.importances_mean, kind="stable")
    return [{"feature": X_test.columns[i], "importance": to_json_value(found.importances_mean[i]),
             "std": to_json_value(found.importances_std[i])} for i in order[:TOP_IMPORTANCE]]


def _overfit_note(task, train, test):
    if task == "regression" and train["r2"] is not None and test["r2"] is not None and train["r2"] - test["r2"] > 0.2:
        return "The model scores much better on the training rows than on the held-out rows: it may be memorising."
    if task == "classification" and train["accuracy"] - test["accuracy"] > 0.1:
        return "The model scores much better on the training rows than on the held-out rows: it may be memorising."
    return None


def run_experiment(df, types, config):
    """Check the settings, split, fit on the training rows, evaluate on the held-out rows.

    df, types : the cleaned dataset and its {column: type} (never changed)
    config    : {"model", "target", "predictors", "test_size", "seed", "split", "time_column", "positive_class"}
    Raises DataError with a plain message for anything the user can fix.
    """
    cfg = parse_config(config, df, types)
    task, model_id = cfg["task"], cfg["model"]
    prep = prepare_data(df, types, cfg)
    X, y = prep["X"], prep["y"]
    train, test = split_rows(prep, cfg)
    if model_id == "svm" and len(train) > MAX_SVC_ROWS:
        raise DataError(f"The Support Vector Machine is too slow for {len(train):,} training rows (the limit is "
                        f"{MAX_SVC_ROWS:,}). Use another model or filter the data first.")

    pipeline = make_pipeline(model_id, prep["numeric"], prep["categorical"])
    notes = list(prep["notes"])
    try:
        converged = _fit(pipeline, X.iloc[train], y[train])
        pred_test, pred_train = pipeline.predict(X.iloc[test]), pipeline.predict(X.iloc[train])
        if task == "regression":
            test_m, train_m = M.regression_metrics(y[test], pred_test), M.regression_metrics(y[train], pred_train)
            baseline = M.regression_baseline(y[train], y[test])
        else:
            names = [prep["negative"], prep["positive"]]            # index 0 / 1
            test_m, train_m = M.classification_metrics(y[test], pred_test), M.classification_metrics(y[train], pred_train)
            baseline = M.classification_baseline(y[train], y[test], names)
        importance = _importance(pipeline, X.iloc[test], y[test], task, cfg["seed"])
    except DataError:
        raise
    except Exception as err:        # a model can still fail on odd data: say so plainly, never crash
        logging.warning("run_experiment failed: %s", type(err).__name__)
        raise DataError("The model could not be trained with these settings. Try other predictors or another model.")
    if not converged:
        notes.append("The solver did not fully converge, so the results may be less reliable.")
    overfit = _overfit_note(task, train_m, test_m)
    if overfit:
        notes.append(overfit)

    # ---- the held-out rows with their predictions (CSV export) and the plot data ----
    d = prep["d"]
    table = pd.DataFrame({"row": prep["rows"][test]})
    if task == "regression":
        table["actual"], table["predicted"] = y[test], pred_test
        table["residual"] = table["actual"] - table["predicted"]
        keep = np.arange(len(test))
        if len(test) > MAX_PLOT_POINTS:
            keep = np.sort(np.random.RandomState(cfg["seed"]).choice(len(test), MAX_PLOT_POINTS, replace=False))
        plots = {"actual": [to_json_value(v) for v in y[test][keep]],
                 "predicted": [to_json_value(v) for v in pred_test[keep]],
                 "residual": [to_json_value(v) for v in (y[test] - pred_test)[keep]],
                 "shown": int(len(keep)), "total": int(len(test))}
    else:
        table["actual"] = np.where(y[test] == 1, prep["positive"], prep["negative"])
        table["predicted"] = np.where(pred_test == 1, prep["positive"], prep["negative"])
        table["correct"] = table["actual"] == table["predicted"]
        plots = {"labels": [prep["negative"], prep["positive"]], "confusion": test_m["confusion"]}
    originals = d[cfg["predictors"]].iloc[test].reset_index(drop=True)
    predictions = pd.concat([table, originals], axis=1).sort_values("row", kind="stable").reset_index(drop=True)

    data = {**prep["counts"], "train_rows": int(len(train)), "test_rows": int(len(test))}
    if task == "classification":
        data["classes"] = prep["class_counts"]
    result = {
        "model": {"id": model_id, "label": MODELS[model_id]["label"], "task": task},
        "settings": {k: cfg[k] for k in ("target", "predictors", "test_size", "seed", "split", "time_column")}
                    | ({"positive_class": prep["positive"], "negative_class": prep["negative"]}
                       if task == "classification" else {}),
        "data": data, "metrics": test_m, "train_metrics": train_m, "baseline": baseline,
        "summary": M.summarize(task, len(test), test_m, baseline, prep.get("positive")),
        "plots": plots, "importance": importance, "notes": notes,
    }
    return Outcome(result, predictions, pipeline)


def predictions_csv(predictions):
    """The held-out rows as CSV bytes (UTF-8 with BOM, so Excel reads accents correctly)."""
    return predictions.to_csv(index=False).encode("utf-8-sig")