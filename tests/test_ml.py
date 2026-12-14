"""Tests for backend/ml/: safeguards, no leakage, reproducibility, metrics and the four models.

The data is synthetic and built so that the right answers are known (y_num = 3*x1 - 2*x2 + ..., and
y_cls is 'yes' when x1 is positive). No web app is needed.
"""
import io
import json

import numpy as np
import pandas as pd
import pytest

from backend.data_io import DataError
from backend.ml import metrics as M
from backend.ml import prepare, train
from backend.ml.models import METRIC_HELP, MODELS, model_list
from backend.ml.train import predictions_csv, run_experiment

TYPES = {"x1": "numeric", "x2": "numeric", "noise": "numeric", "group": "categorical", "flag": "boolean",
         "date": "datetime", "y_num": "numeric", "y_cls": "categorical", "passed": "boolean", "y01": "numeric"}
REGRESSION = ["linear_regression"]
CLASSIFIERS = ["logistic_regression", "svm", "naive_bayes"]


def make_frame(n=200, seed=0):
    rng = np.random.RandomState(seed)
    df = pd.DataFrame({"x1": rng.normal(size=n), "x2": rng.normal(size=n), "noise": rng.normal(size=n),
                       "group": rng.choice(["A", "B", "C"], n), "flag": rng.rand(n) > 0.5,
                       "date": pd.date_range("2024-01-01", periods=n, freq="D")})
    df["y_num"] = 3 * df.x1 - 2 * df.x2 + (df.group == "A") + 0.3 * rng.normal(size=n)
    df["y_cls"] = np.where(df.x1 + 0.3 * rng.normal(size=n) > 0, "yes", "no")
    df["passed"] = df.y_cls == "yes"
    df["y01"] = (df.y_cls == "yes").astype(int)
    df.loc[rng.choice(n, 15, replace=False), "x1"] = np.nan          # missing predictor values
    df.loc[rng.choice(n, 15, replace=False), "group"] = None
    return df


@pytest.fixture
def df():
    return make_frame()


def cfg(model="linear_regression", target=None, predictors=("x1", "x2", "group"), **extra):
    target = target or ("y_num" if MODELS[model]["task"] == "regression" else "y_cls")
    return {"model": model, "target": target, "predictors": list(predictors), **extra}


def run(df, **kw):
    return run_experiment(df, TYPES, cfg(**kw))


# ---- the four models -------------------------------------------------------------------------------
def test_the_four_models_are_registered_with_the_right_task():
    assert {m["id"]: m["task"] for m in model_list()} == {
        "linear_regression": "regression", "logistic_regression": "classification",
        "svm": "classification", "naive_bayes": "classification"}


def test_linear_regression_learns_the_known_relationship(df):
    out = run(df, predictors=("x1", "x2", "group"))
    assert out.result["metrics"]["r2"] > 0.9
    assert out.result["metrics"]["mae"] < out.result["baseline"]["mae"] / 3
    assert out.result["data"]["train_rows"] == 160 and out.result["data"]["test_rows"] == 40


@pytest.mark.parametrize("model", CLASSIFIERS)
def test_each_classifier_beats_the_baseline(df, model):
    out = run(df, model=model, predictors=("x1", "x2", "group", "flag"))
    m = out.result["metrics"]
    assert m["accuracy"] >= 0.8 and m["accuracy"] > out.result["baseline"]["accuracy"] - 0.05
    assert out.result["model"]["task"] == "classification" and out.result["plots"]["labels"] == ["no", "yes"]


@pytest.mark.parametrize("model", REGRESSION + CLASSIFIERS)
def test_result_is_plain_json(df, model):
    out = run(df, model=model, predictors=("x1", "x2", "group", "flag", "date"))
    json.dumps(out.result, allow_nan=False)             # no numpy types, no NaN


# ---- the numbers are the right numbers -----------------------------------------------------------------
def test_regression_metrics_match_a_hand_calculation(df):
    out = run(df)
    p = out.predictions
    err = p["actual"] - p["predicted"]
    assert out.result["metrics"]["mae"] == pytest.approx(err.abs().mean())
    assert out.result["metrics"]["rmse"] == pytest.approx(np.sqrt((err ** 2).mean()))
    r2 = 1 - (err ** 2).sum() / ((p["actual"] - p["actual"].mean()) ** 2).sum()
    assert out.result["metrics"]["r2"] == pytest.approx(r2)
    assert np.allclose(p["residual"], err)


def test_classification_metrics_match_the_confusion_matrix(df):
    out = run(df, model="logistic_regression", predictors=("x1", "x2"))
    (tn, fp), (fn, tp) = out.result["metrics"]["confusion"]
    m, n = out.result["metrics"], out.result["data"]["test_rows"]
    assert tn + fp + fn + tp == n
    assert m["accuracy"] == pytest.approx((tn + tp) / n)
    assert m["precision"] == pytest.approx(tp / (tp + fp)) and m["recall"] == pytest.approx(tp / (tp + fn))
    assert m["f1"] == pytest.approx(2 * tp / (2 * tp + fp + fn))
    p = out.predictions                                  # the table agrees with the matrix
    assert int(((p.actual == "yes") & (p.predicted == "yes")).sum()) == tp


def test_positive_class_is_stated_and_can_be_changed(df):
    default = run(df, model="logistic_regression", predictors=("x1", "x2"))
    flipped = run(df, model="logistic_regression", predictors=("x1", "x2"), positive_class="no")
    assert default.result["settings"]["positive_class"] == "yes"
    assert flipped.result["settings"]["positive_class"] == "no" and flipped.result["settings"]["negative_class"] == "yes"
    (tn, fp), (fn, tp) = default.result["metrics"]["confusion"]
    assert flipped.result["metrics"]["confusion"] == [[tp, fn], [fp, tn]]


def test_only_held_out_rows_are_scored_and_train_numbers_are_labelled(df):
    out = run(df, model="svm", predictors=("x1", "x2"))
    assert out.result["data"]["test_rows"] == len(out.predictions) == 40
    assert "train_metrics" in out.result and out.result["train_metrics"] != out.result["metrics"]


def test_importance_ranks_the_informative_column_first(df):
    out = run(df, predictors=("x1", "x2", "noise"))
    ranked = [r["feature"] for r in out.result["importance"]]
    assert ranked[0] == "x1" and ranked[-1] == "noise"


def test_summary_sentences_restate_the_numbers():
    base = {"mae": 5.0}
    assert "worse than simply predicting the average" in " ".join(
        M.summarize("regression", 40, {"mae": 9.0, "r2": -0.3}, base))
    assert "75%" in " ".join(M.summarize("regression", 40, {"mae": 2.0, "r2": 0.75}, base))
    cls = {"accuracy": 0.9, "precision": 0.0, "recall": 0.0, "confusion": [[36, 0], [4, 0]]}
    text = " ".join(M.summarize("classification", 40, cls, {"label": "Always predict 'no'", "class": "no", "accuracy": 0.9}, "yes"))
    assert "never predicted 'yes'" in text and "Always answering 'no' would be right 90%" in text


# ---- no leakage, reproducibility, splits ---------------------------------------------------------------------
def test_the_pipeline_is_fitted_on_the_training_rows_only(df):
    out = run(df, predictors=("x1", "x2"))
    test_rows = set(out.predictions["row"] - 1)
    train = df[~df.index.isin(test_rows)]
    medians = out.pipeline.named_steps["prep"].named_transformers_["numeric"].named_steps["impute"].statistics_
    assert medians == pytest.approx(train[["x1", "x2"]].median().to_numpy())
    assert medians[0] != pytest.approx(df["x1"].median())          # it really differs from the all-rows median
    scaler = out.pipeline.named_steps["prep"].named_transformers_["numeric"].named_steps["scale"]
    assert scaler.n_samples_seen_ == len(train)


def test_categories_are_learned_from_training_rows_and_unseen_ones_do_not_break_prediction():
    df = make_frame()
    df.loc[df.index[-1], "group"] = "Z"                           # a category only the (last) test row has
    out = run_experiment(df, TYPES, cfg(predictors=("x1", "group"), split="chronological", time_column="date"))
    known = out.pipeline.named_steps["prep"].named_transformers_["categorical"].named_steps["onehot"].categories_[0]
    assert "Z" not in known and out.result["data"]["test_rows"] == 40


def test_same_seed_same_result_other_seed_other_split(df):
    a, b = run(df, seed=7), run(df, seed=7)
    assert a.result == b.result and a.predictions.equals(b.predictions)
    assert not run(df, seed=8).predictions["row"].equals(a.predictions["row"])


def test_random_split_is_stratified(df):
    out = run(df, model="naive_bayes", predictors=("x1",))
    share = (out.predictions.actual == "yes").mean()
    assert share == pytest.approx((df.y_cls == "yes").mean(), abs=0.06)


def test_chronological_split_tests_on_the_newest_rows(df):
    shuffled = df.sample(frac=1, random_state=1).reset_index(drop=True)      # row order must not matter
    out = run_experiment(shuffled, TYPES, cfg(split="chronological", time_column="date", test_size=0.25))
    test = shuffled.iloc[out.predictions["row"] - 1]
    train = shuffled[~shuffled.index.isin(out.predictions["row"] - 1)]
    assert len(test) == 50 and train["date"].max() < test["date"].min()


def test_rows_without_a_target_are_left_out_and_counted(df):
    df.loc[:9, "y_num"] = np.nan
    out = run(df)
    assert out.result["data"]["dropped_missing_target"] == 10 and out.result["data"]["rows_used"] == 190
    assert any("10 rows with no value for 'y_num'" in n for n in out.result["notes"])
    assert set(out.predictions["row"]).isdisjoint(range(1, 11))


def test_rows_without_a_date_are_left_out_of_a_chronological_split(df):
    df.loc[:4, "date"] = pd.NaT
    out = run_experiment(df, TYPES, cfg(split="chronological", time_column="date"))
    assert out.result["data"]["dropped_missing_time"] == 5


def test_boolean_and_numeric_targets_work_as_classes(df):
    b = run(df, model="logistic_regression", target="passed", predictors=("x1", "x2"))
    assert b.result["settings"]["positive_class"] == "True" and b.result["metrics"]["accuracy"] > 0.8
    n = run(df, model="naive_bayes", target="y01", predictors=("x1", "x2"))
    assert n.result["settings"]["positive_class"] == "1" and n.result["plots"]["labels"] == ["0", "1"]


def test_datasets_are_not_changed_and_other_columns_do_not_matter(df):
    before = df.copy()
    run(df, predictors=("x1", "date", "flag"))
    pd.testing.assert_frame_equal(df, before)


def test_date_and_boolean_predictors_are_accepted(df):
    out = run(df, predictors=("x1", "date", "flag", "group"))
    assert out.result["metrics"]["r2"] is not None
    assert any("Date predictors are used as a number of days" in n for n in out.result["notes"])


def test_constant_predictor_is_noted_not_fatal(df):
    df["same"] = 1.0
    out = run_experiment(df, {**TYPES, "same": "numeric"}, cfg(predictors=("x1", "same")))
    assert any("same value in every row" in n for n in out.result["notes"])


def test_overfitting_is_flagged():
    rng = np.random.RandomState(3)
    df = pd.DataFrame({f"c{i}": rng.normal(size=40) for i in range(30)})      # 30 noise columns, 40 rows
    df["y"] = rng.normal(size=40)
    types = {c: "numeric" for c in df.columns}
    out = run_experiment(df, types, {"model": "linear_regression", "target": "y",
                                     "predictors": [c for c in df.columns if c != "y"]})
    assert any("memorising" in n for n in out.result["notes"])


# ---- the predictions export ---------------------------------------------------------------------------------------
def test_predictions_csv_has_only_held_out_rows_and_the_predictors(df):
    out = run(df, predictors=("x1", "group"))
    raw = predictions_csv(out.predictions)
    assert raw.startswith(b"\xef\xbb\xbf")
    table = pd.read_csv(io.BytesIO(raw))
    assert list(table.columns) == ["row", "actual", "predicted", "residual", "x1", "group"]
    assert len(table) == 40 and table["row"].is_monotonic_increasing
    assert table["actual"].to_numpy() == pytest.approx(df.loc[table["row"] - 1, "y_num"].to_numpy())


def test_classification_table_has_a_correct_column(df):
    out = run(df, model="svm", predictors=("x1",))
    assert list(out.predictions.columns)[:4] == ["row", "actual", "predicted", "correct"]
    assert out.predictions["correct"].mean() == pytest.approx(out.result["metrics"]["accuracy"])


def test_regression_plot_data_is_capped(df, monkeypatch):
    monkeypatch.setattr(train, "MAX_PLOT_POINTS", 10)
    out = run(df)
    plots = out.result["plots"]
    assert plots["shown"] == len(plots["actual"]) == 10 and plots["total"] == 40


# ---- safeguards: every one gives a plain message --------------------------------------------------------------------
BAD = [
    ({"target": "x1", "predictors": ["x1", "x2"]}, "cannot also be a predictor"),
    ({"predictors": []}, "at least one predictor"),
    ({"predictors": "x1"}, "at least one predictor"),
    ({"predictors": ["x1", "x1"]}, "only be chosen once"),
    ({"predictors": ["x1", "nope"]}, "'nope' does not exist"),
    ({"target": "nope"}, "Choose the target"),
    ({"target": None}, "Choose the target"),
    ({"model": "forest"}, "Choose a model"),
    ({"model": 5}, "Choose a model"),
    ({"target": "group"}, "predicts a number, but 'group' is categorical"),
    ({"target": "date"}, "predicts a number"),
    ({"model": "svm", "target": "date"}, "cannot be the target"),
    ({"test_size": 0}, "between 10% and 50%"),
    ({"test_size": 0.9}, "between 10% and 50%"),
    ({"test_size": "0.2"}, "between 10% and 50%"),
    ({"test_size": float("nan")}, "between 10% and 50%"),
    ({"test_size": True}, "between 10% and 50%"),
    ({"seed": -1}, "random seed"),
    ({"seed": 1.5}, "random seed"),
    ({"seed": True}, "random seed"),
    ({"split": "shuffle"}, "'random' or 'chronological'"),
    ({"split": "chronological"}, "needs a date column"),
    ({"split": "chronological", "time_column": "x1"}, "not a date column"),
    ({"split": "chronological", "time_column": "nope"}, "needs a date column"),
    ({"model": "svm", "target": "y_cls", "positive_class": "maybe"}, "positive class must be one of"),
    ({"model": "svm", "positive_class": ["yes"]}, "positive class must be one of"),
    ({"model": "svm", "target": "x1", "predictors": ["x2", "noise"]}, "number with many values"),
]


@pytest.mark.parametrize("change, message", BAD)
def test_bad_settings_give_a_plain_message(df, change, message):
    config = {**cfg(predictors=("x1", "x2")), **change}
    with pytest.raises(DataError, match=message):
        run_experiment(df, TYPES, config)


@pytest.mark.parametrize("config", [None, [], "model", 5, {}, {"model": None}, {"model": "svm", "predictors": None},
                                    {"model": "svm", "target": ["y_cls"]}, {"model": "svm", "target": "y_cls",
                                                                           "predictors": [["x1"]]}])
def test_garbage_settings_only_ever_raise_a_data_error(df, config):
    with pytest.raises(DataError):
        run_experiment(df, TYPES, config)


def test_too_few_rows(df):
    with pytest.raises(DataError, match="Only 20 rows can be used.*At least 30 rows"):
        run_experiment(df.head(20), TYPES, cfg())
    df.loc[10:, "y_num"] = np.nan
    with pytest.raises(DataError, match="At least 30 rows"):
        run(df)


def test_target_with_one_value_or_too_many_classes_or_a_tiny_class(df):
    with pytest.raises(DataError, match="same value in every row"):
        run(df.assign(y_num=5.0))
    with pytest.raises(DataError, match="only one value \\('yes'\\)"):
        run(df.assign(y_cls="yes"), model="svm")
    three = df.assign(y_cls=np.where(df.index % 3 == 0, "a", np.where(df.index % 3 == 1, "b", "c")))
    with pytest.raises(DataError, match="3 different values, but these models separate exactly two"):
        run(three, model="svm")
    tiny = df.assign(y_cls=np.where(df.index < 3, "rare", "common"))
    with pytest.raises(DataError, match="class 'rare' has only 3 rows"):
        run(tiny, model="naive_bayes")


def test_empty_and_id_like_predictors_are_refused(df):
    with pytest.raises(DataError, match="no values at all: 'x2'"):
        run(df.assign(x2=np.nan), predictors=("x1", "x2"))
    ids = df.assign(group=[f"id{i}" for i in range(len(df))])
    with pytest.raises(DataError, match="too many different values.*'group'"):
        run(ids, predictors=("x1", "group"))


def test_chronological_training_rows_with_one_class_are_refused():
    df = make_frame()
    df["y_cls"] = np.where(df.index < 170, "no", "yes")              # the oldest 170 rows are all 'no'
    with pytest.raises(DataError, match="training rows contain only one class"):
        run_experiment(df, TYPES, cfg(model="svm", predictors=("x1",), split="chronological", time_column="date"))


def test_a_held_out_set_with_one_class_is_noted():
    df = make_frame()
    df["y_cls"] = np.where(df.index < 170, np.where(df.index % 2 == 0, "no", "yes"), "yes")   # the newest 30 are all 'yes'
    out = run_experiment(df, TYPES, cfg(model="logistic_regression", predictors=("x1",), split="chronological",
                                        time_column="date", test_size=0.1))
    assert any("only one class" in n for n in out.result["notes"])


def test_the_svm_refuses_very_large_training_sets(df, monkeypatch):
    monkeypatch.setattr(train, "MAX_SVC_ROWS", 50)
    with pytest.raises(DataError, match="too slow for 160 training rows"):
        run(df, model="svm")
    run(df, model="naive_bayes")                                      # other models are not limited


def test_a_model_failure_becomes_a_plain_message(df, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("internal detail")
    monkeypatch.setattr(train, "_fit", boom)
    with pytest.raises(DataError, match="could not be trained with these settings") as err:
        run(df)
    assert "internal detail" not in str(err.value)


# ---- help texts --------------------------------------------------------------------------------------------------------
def test_every_metric_has_a_plain_language_explanation(df):
    reg, cls = run(df), run(df, model="svm")
    for key in list(reg.result["metrics"]) + list(cls.result["metrics"]):
        assert key in METRIC_HELP
    assert "importance" in METRIC_HELP and "baseline" in METRIC_HELP and prepare.MIN_ROWS == 30


@pytest.mark.parametrize("model", CLASSIFIERS)
def test_a_rare_class_is_still_predicted(model):
    """Regression test: with ~8% positives the models must not just answer the majority class."""
    rng = np.random.RandomState(1)
    n = 600
    x = rng.normal(size=n)
    df = pd.DataFrame({"x1": x, "x2": rng.normal(size=n)})
    df["y_cls"] = np.where(x + 0.2 * rng.normal(size=n) > 1.4, "yes", "no")     # rare, but learnable
    out = run_experiment(df, TYPES, cfg(model=model, predictors=("x1", "x2"), positive_class="yes"))
    assert out.result["metrics"]["recall"] > 0 and out.result["metrics"]["precision"] > 0
    assert out.result["importance"][0]["feature"] == "x1" and out.result["importance"][0]["importance"] > 0