"""The four required models and the plain-language help shown next to the settings and results.

Regression predicts a NUMBER; classification predicts one of TWO classes (yes/no style).
Each model is built fresh for every run, so nothing is shared between runs.
"""
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.naive_bayes import GaussianNB
from sklearn.svm import SVC

MODELS = {
    "linear_regression": {
        "label": "Linear Regression", "task": "regression", "build": lambda: LinearRegression(),
        "about": "Predicts a number as a weighted sum of the predictors. Simple, fast and easy to explain.",
    },
    "logistic_regression": {
        "label": "Logistic Regression", "task": "classification", "build": lambda: LogisticRegression(max_iter=1000, class_weight="balanced"),
        "about": "Predicts one of two classes by estimating the chance of each from a weighted sum of the predictors.",
    },
    "svm": {
        "label": "Support Vector Machine (SVC)", "task": "classification", "build": lambda: SVC(kernel="rbf", class_weight="balanced"),
        "about": "Predicts one of two classes by finding the best boundary between them. Can follow curved boundaries, "
                 "but is slow on large datasets.",
    },
    "naive_bayes": {
        "label": "Naive Bayes (Gaussian)", "task": "classification", "build": lambda: GaussianNB(priors=[0.5, 0.5]),
        "about": "Predicts one of two classes from how typical each predictor value is for each class, treating the "
                 "predictors as independent. Very fast.",
    },
}

SETTING_HELP = {
    "target": "The column you want to predict. It can never also be a predictor.",
    "predictors": "The columns the model may use. Missing values are filled in and text columns are encoded automatically, "
                  "using the training rows only.",
    "test_size": "Share of rows kept aside and never shown to the model while it learns. All results are measured on them.",
    "seed": "Makes the random split repeatable: the same seed gives the same split and the same results.",
    "split": "Random: rows are shuffled before splitting. Chronological: the oldest rows train the model and the newest "
             "rows test it, which is the honest choice when the data is a time series.",
    "time_column": "The date column that orders the rows for a chronological split.",
    "positive_class": "The class the precision, recall and F1 scores are about (for example the customers who leave).",
}

METRIC_HELP = {
    "mae": "Mean absolute error: the average size of the prediction error, in the unit of the target. Lower is better.",
    "rmse": "Root mean squared error: like MAE but large errors count more. Lower is better.",
    "r2": "R squared: share of the variation in the target that the model explains. 1 is perfect, 0 is no better than "
          "predicting the average, below 0 is worse than that.",
    "accuracy": "Share of held-out rows classified correctly. Misleading when one class is much bigger than the other.",
    "precision": "Of the rows the model labelled positive, the share that really are positive.",
    "recall": "Of the rows that really are positive, the share the model found.",
    "f1": "A single score that balances precision and recall (their harmonic mean).",
    "confusion": "Counts of held-out rows: real class (rows) against predicted class (columns). The diagonal is correct.",
    "importance": "How much the score (R squared, or F1 for classification) drops when one column is shuffled on the "
                  "held-out rows. A bigger drop means the model relies on that column more.",
    "baseline": "What a model that ignores all predictors would score. A useful model must beat it.",
}


def model_list():
    """What the interface needs to know about the models (no code objects)."""
    return [{"id": key, "label": m["label"], "task": m["task"], "about": m["about"]} for key, m in MODELS.items()]