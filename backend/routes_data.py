"""Routes for the Data Import, Data Cleaning and Data Explorer pages.

Routes stay thin: they read the request, call the data modules and return JSON.
Problems the user can fix raise DataError, which main.py turns into a 400 message.
"""
import re

from fastapi import APIRouter, Response, UploadFile
from pydantic import BaseModel

from backend import cleaning, profiling
from backend.data_store import store
from backend.data_io import get_rows
from backend.ml.store import last_run
from backend.report_store import report

router = APIRouter(prefix="/api")


class TypeChange(BaseModel):
    column: str
    to: str


class CleanStep(BaseModel):
    op: str
    params: dict = {}


# ---- Data Import ----------------------------------------------------------
@router.post("/data/upload")
def upload(file: UploadFile):
    store.load(file.file.read(), file.filename or "")
    report.clear()          # charts of the old dataset do not belong to the new one
    last_run.clear()        # neither does a model that was trained on it
    return store.info()


@router.get("/data/info")
def info():
    return store.info()


@router.patch("/data/types")
def change_type(body: TypeChange):
    result = store.set_original_type(body.column, body.to)
    return {**result, **store.info()}


# ---- Data Explorer (also used for the Import preview) -----------------------
@router.get("/data/rows")
def rows(view: str = "cleaned", page: int = 1, page_size: int = 50,
         sort: str = "", desc: bool = False, search: str = ""):
    df, types = store.view(view)
    return get_rows(df, types, page, page_size, sort or None, desc, search)


@router.get("/data/column")
def column(name: str, view: str = "cleaned"):
    df, types = store.view(view)
    return profiling.column_stats(df, types, name)


@router.get("/data/export")
def export(view: str = "cleaned"):
    content = store.export_csv(view)
    base = re.sub(r"\.[^.]*$", "", store.meta["name"]) or "data"
    base = re.sub(r"[^A-Za-z0-9_.-]", "_", base)
    return Response(content, media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{base}_{view}.csv"'})


# ---- Data Cleaning -----------------------------------------------------------
@router.get("/clean/profile")
def profile(view: str = "cleaned"):
    df, types = store.view(view)
    return profiling.profile(df, types)


@router.get("/clean/duplicates")
def duplicates():
    df, types = store.view("cleaned")
    return cleaning.duplicate_info(df, types)


@router.post("/clean/preview")
def preview(step: CleanStep):
    return {"description": store.preview(step.op, step.params)}


@router.post("/clean/apply")
def apply_step(step: CleanStep):
    return store.apply(step.op, step.params)


@router.get("/clean/log")
def log():
    return store.log()


@router.delete("/clean/steps/{step_id}")
def undo(step_id: int):
    store.undo(step_id)
    return store.info()
