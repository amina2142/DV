"""The /api/ml routes through the real web app (needs FastAPI and httpx, like the other API tests).

The small dataset of conftest.py has only 9 rows (too few for a model), so these tests upload a
120-row CSV of their own: hours and age predict score (a number) and passed (yes/no).
"""
import io

import numpy as np
import pandas as pd


def student_csv(n=120, seed=0):
    rng = np.random.RandomState(seed)
    df = pd.DataFrame({"hours": rng.uniform(0, 10, n).round(1), "age": rng.randint(18, 30, n),
                       "group": rng.choice(["north", "south", "east"], n)})
    df["score"] = (40 + 5 * df.hours + rng.normal(0, 3, n)).round(1)
    df["passed"] = np.where(df.score > 65, "yes", "no")
    df.loc[rng.choice(n, 6, replace=False), "hours"] = np.nan               # a few missing values
    return df.to_csv(index=False).encode()


def upload(client, content=None, name="students.csv"):
    r = client.post("/api/data/upload", files={"file": (name, content or student_csv(), "text/csv")})
    assert r.status_code == 200, r.text


def train(client, **config):
    return client.post("/api/ml/train", json={"config": config})


REGRESSION = {"model": "linear_regression", "target": "score", "predictors": ["hours", "age", "group"]}
CLASSIFICATION = {"model": "logistic_regression", "target": "passed", "predictors": ["hours", "age"]}


def test_options_list_the_four_models_and_the_help(client):
    body = client.get("/api/ml/options").json()
    assert [m["id"] for m in body["models"]] == ["linear_regression", "logistic_regression", "svm", "naive_bayes"]
    assert {"mae", "rmse", "r2", "accuracy", "precision", "recall", "f1", "confusion"} <= set(body["metric_help"])
    assert body["limits"]["min_rows"] == 30 and "seed" in body["setting_help"]


def test_train_a_regression_model(client):
    upload(client)
    r = train(client, **REGRESSION)
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["model"]["task"] == "regression" and result["metrics"]["r2"] > 0.8
    assert result["data"]["rows_total"] == 120 and result["data"]["test_rows"] == 24
    assert client.get("/api/ml/result").json()["result"] == result          # the page can come back to it


def test_train_a_classification_model_and_export_the_predictions(client):
    upload(client)
    result = train(client, **CLASSIFICATION, positive_class="True").json()      # yes/no is read as a boolean column
    assert result["model"]["task"] == "classification" and result["metrics"]["accuracy"] > 0.8
    assert result["settings"]["positive_class"] == "True"
    csv = client.get("/api/ml/predictions")
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert 'filename="logistic_regression_predictions.csv"' in csv.headers["content-disposition"]
    table = pd.read_csv(io.BytesIO(csv.content))
    assert len(table) == result["data"]["test_rows"] and list(table.columns)[:4] == ["row", "actual", "predicted", "correct"]


def test_mistakes_give_a_message_not_an_error(client):
    upload(client)
    for config, message in [
        ({**REGRESSION, "predictors": ["hours", "score"]}, "cannot also be a predictor"),
        ({**REGRESSION, "target": "group"}, "predicts a number"),
        ({**CLASSIFICATION, "target": "hours", "predictors": ["age"]}, "number with many values"),
        ({"model": "svm"}, "Choose the target"),
        ({}, "Choose a model"),
    ]:
        r = train(client, **config)
        assert r.status_code == 400 and message in r.json()["detail"], (config, r.text)


def test_too_few_rows_gives_a_message(loaded):                    # `loaded` = the 9-row dataset of conftest.py
    r = train(loaded, model="linear_regression", target="value", predictors=["id"])
    assert r.status_code == 400 and "At least 30 rows" in r.json()["detail"]


def test_no_dataset_gives_a_message(client):
    r = train(client, **REGRESSION)
    assert r.status_code == 400 and "No dataset" in r.json()["detail"]


def test_nothing_to_export_before_training(client):
    assert client.get("/api/ml/result").json() == {"result": None}
    r = client.get("/api/ml/predictions")
    assert r.status_code == 400 and "Train a model first" in r.json()["detail"]


def test_a_new_upload_clears_the_model_result(client):
    upload(client)
    train(client, **REGRESSION)
    assert client.get("/api/ml/result").json()["result"] is not None
    upload(client, student_csv(seed=1))
    assert client.get("/api/ml/result").json() == {"result": None}
    assert client.get("/api/ml/predictions").status_code == 400
