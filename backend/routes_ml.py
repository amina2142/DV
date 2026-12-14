"""Routes for the Machine Learning Studio page (the page itself is built in Session 7).

Routes stay thin: the work is done by backend/ml/. Problems the user can fix raise DataError,
which main.py turns into a 400 message. Normal `def` routes (not async): training blocks.
"""
import re

from fastapi import APIRouter, Response
from pydantic import BaseModel

from backend.data_io import DataError
from backend.data_store import store
from backend.ml import prepare, train
from backend.ml.models import METRIC_HELP, SETTING_HELP, model_list
from backend.ml.store import last_run

router = APIRouter(prefix="/api/ml")


class TrainBody(BaseModel):
    config: dict          # checked by backend/ml/prepare.parse_config, so a bad value is a message, not a 422


@router.get("/options")
def options():
    """Models, limits and the plain-language help for the setup panel and the results."""
    return {"models": model_list(), "setting_help": SETTING_HELP, "metric_help": METRIC_HELP,
            "limits": {"min_rows": prepare.MIN_ROWS, "min_class_rows": prepare.MIN_CLASS_ROWS,
                       "max_predictors": prepare.MAX_PREDICTORS, "max_category_values": prepare.MAX_CATEGORY_VALUES,
                       "max_svc_rows": prepare.MAX_SVC_ROWS, "test_size": list(prepare.TEST_SIZE_RANGE),
                       "default_test_size": prepare.DEFAULT_TEST_SIZE, "default_seed": prepare.DEFAULT_SEED}}


@router.post("/train")
def train_model(body: TrainBody):
    """Train on the cleaned data and keep the result (replaces the previous run)."""
    df, types = store.view("cleaned")
    outcome = train.run_experiment(df, types, body.config)
    last_run.set(outcome)
    return outcome.result


@router.get("/result")
def result():
    """The last run, or {"result": null} when there is none."""
    return {"result": last_run.result}


@router.get("/predictions")
def predictions():
    """The held-out rows with actual and predicted values, as a CSV download."""
    if last_run.predictions is None:
        raise DataError("No model has been trained yet. Train a model first.")
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", last_run.result["model"]["id"])
    return Response(train.predictions_csv(last_run.predictions), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}_predictions.csv"'})
