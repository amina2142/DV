"""Routes for the Visualization and Dashboard & KPIs pages.

Routes stay thin: they read the request and call dashboard.py / report_store.py / charts.py.
Problems the user can fix raise DataError, which main.py turns into a 400 message.
These are normal `def` routes (not async), so FastAPI runs them in a thread pool.
"""
import re

from fastapi import APIRouter, Response
from pydantic import BaseModel

from backend import dashboard
from backend.data_store import store
from backend.report_store import report

router = APIRouter(prefix="/api")


class ChartRequest(BaseModel):
    spec: dict
    theme: str = "dark"
    filters: list = []


class SpecBody(BaseModel):
    spec: dict


class MoveBody(BaseModel):
    direction: str


class RenderRequest(BaseModel):
    theme: str = "dark"
    filters: list = []


class KpiRequest(BaseModel):
    column: str | None = None
    filters: list = []


# ---- chart builder and dashboard -------------------------------------------------
@router.get("/filters/options")
def filter_options():
    """Column list with types, plus the values or range each filter control needs."""
    df, types = store.view("cleaned")
    return dashboard.filter_options(df, types)


@router.post("/chart")
def chart(body: ChartRequest):
    """Draw one chart from a spec (used by the builder preview)."""
    df, types = store.view("cleaned")
    return dashboard.draw_chart(df, types, body.spec, body.theme, body.filters)


@router.post("/kpis")
def kpi(body: KpiRequest):
    df, types = store.view("cleaned")
    return dashboard.kpi_summary(df, types, body.column, body.filters)


@router.get("/filtered/export")
def export_filtered(filters: str = "[]"):
    df, types = store.view("cleaned")
    content = dashboard.filtered_csv(df, types, dashboard.parse_filters(filters))
    base = re.sub(r"\.[^.]*$", "", store.meta["name"]) or "data"
    base = re.sub(r"[^A-Za-z0-9_.-]", "_", base)
    return Response(content, media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{base}_filtered.csv"'})


# ---- the report (list of chart specs) ----------------------------------------------
@router.get("/report")
def report_list():
    store.require()
    return {"charts": report.list()}


@router.post("/report/charts")
def report_add(body: SpecBody):
    _, types = store.view("cleaned")
    return {"count": report.add(body.spec, dict(types))}


@router.put("/report/charts/{index}")
def report_replace(index: int, body: SpecBody):
    _, types = store.view("cleaned")
    report.replace(index, body.spec, dict(types))
    return {"count": len(report.list())}


@router.delete("/report/charts/{index}")
def report_remove(index: int):
    store.require()
    report.remove(index)
    return {"count": len(report.list())}


@router.post("/report/charts/{index}/move")
def report_move(index: int, body: MoveBody):
    store.require()
    report.move(index, body.direction)
    return {"charts": report.list()}


@router.post("/report/render")
def report_render(body: RenderRequest):
    """Draw every chart of the report from the rows that match the dashboard filters."""
    df, types = store.view("cleaned")
    return {"charts": dashboard.render_report(df, types, report.list(), body.filters, body.theme)}
