"""Metrics and the plain-language summary. Pure functions: numbers in, numbers or text out.

Always called with HELD-OUT rows (the test set). Training-set numbers are labelled as such elsewhere.
"""
import numpy as np
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, mean_absolute_error,
                             mean_squared_error, precision_score, r2_score, recall_score)

from backend.data_io import to_json_value


def regression_metrics(y_true, y_pred):
    """MAE, RMSE and R2 (None when R2 cannot be calculated, e.g. a constant target)."""
    return {"mae": to_json_value(mean_absolute_error(y_true, y_pred)),
            "rmse": to_json_value(float(np.sqrt(mean_squared_error(y_true, y_pred)))),
            "r2": to_json_value(r2_score(y_true, y_pred))}


def classification_metrics(y_true, y_pred):
    """y_true and y_pred are 0/1 with 1 = the positive class.
    confusion = [[true negative, false positive], [false negative, true positive]]."""
    kwargs = {"pos_label": 1, "zero_division": 0}
    matrix = confusion_matrix(y_true, y_pred, labels=[0, 1])
    return {"accuracy": to_json_value(accuracy_score(y_true, y_pred)),
            "precision": to_json_value(precision_score(y_true, y_pred, **kwargs)),
            "recall": to_json_value(recall_score(y_true, y_pred, **kwargs)),
            "f1": to_json_value(f1_score(y_true, y_pred, **kwargs)),
            "confusion": [[int(v) for v in row] for row in matrix]}


def regression_baseline(y_train, y_test):
    """The model that ignores every predictor: always answer the average of the training rows."""
    guess = np.full(len(y_test), float(np.mean(y_train)))
    return {"label": "Always predict the average of the training rows",
            "mae": to_json_value(mean_absolute_error(y_test, guess)),
            "rmse": to_json_value(float(np.sqrt(mean_squared_error(y_test, guess))))}


def classification_baseline(y_train, y_test, class_names):
    """Always answer the most common class of the training rows. class_names[0 or 1] is the label."""
    majority = int(np.mean(y_train) >= 0.5)
    return {"label": f"Always predict '{class_names[majority]}'", "class": class_names[majority],
            "accuracy": to_json_value(accuracy_score(y_test, np.full(len(y_test), majority)))}


def _pct(x):
    return f"{x:.0%}"


def summarize(task, n_test, metrics, baseline, positive=None):
    """A few plain sentences that restate the numbers (nothing is added that the numbers do not say)."""
    out = []
    if task == "regression":
        mae, r2 = metrics["mae"], metrics["r2"]
        out.append(f"On {n_test} rows the model never saw, its predictions are off by {mae:.4g} on average (MAE). "
                   f"Always predicting the training average would be off by {baseline['mae']:.4g}.")
        if r2 is None:
            out.append("R squared could not be calculated because the held-out target has no variation.")
        elif r2 < 0:
            out.append("R squared is below 0: on unseen rows the model does worse than simply predicting the average.")
        else:
            out.append(f"It explains {_pct(r2)} of the variation in the target (R squared).")
        return out

    acc, prec, rec = metrics["accuracy"], metrics["precision"], metrics["recall"]
    (tn, fp), (fn, tp) = metrics["confusion"]
    out.append(f"The model classified {_pct(acc)} of {n_test} unseen rows correctly. "
               f"Always answering '{baseline['class']}' would be right {_pct(baseline['accuracy'])} of the time.")
    if tp + fp == 0:
        out.append(f"It never predicted '{positive}', so precision is 0.")
    else:
        out.append(f"Of the rows it labelled '{positive}', {_pct(prec)} really are '{positive}' (precision).")
    if tp + fn == 0:
        out.append(f"The held-out rows contain no real '{positive}', so recall cannot say much.")
    else:
        out.append(f"It found {_pct(rec)} of the real '{positive}' rows (recall).")
    return out
