"""PyBI Studio: web entry point.

Run from the project folder with:  uvicorn backend.main:app --reload
Routes live here only to translate HTTP into calls to the logic modules.
The logic itself (data, analytics, ml, ...) goes in separate modules.
"""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import routes_charts, routes_data, routes_ml, routes_nl, routes_report
from backend.config import llm_available
from backend.data_io import DataError
from backend.nl_chart.spec import ALLOWED_CHARTS, ALLOWED_AGGS, ALLOWED_OPS

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="PyBI Studio")
app.include_router(routes_data.router)       # data import, cleaning, explorer (/api/data/..., /api/clean/...)
app.include_router(routes_charts.router)     # chart builder, dashboard, report list (/api/chart, /api/report/...)
app.include_router(routes_report.router)     # report save, load and HTML export (/api/report/save, load, export)
app.include_router(routes_nl.router)         # text-to-chart (/api/text-to-chart)
app.include_router(routes_ml.router)         # machine learning: options, train, result, predictions (/api/ml/...)


@app.exception_handler(DataError)
def data_error_handler(request: Request, err: DataError):
    """A problem the user can fix: send the message, never a stack trace."""
    return JSONResponse(status_code=400, content={"detail": str(err)})


@app.get("/api/health")
def health():
    """Simple check that the server runs. Also tells the UI which engine
    text-to-chart will use (never returns the key)."""
    return {
        "status": "ok",
        "engine": "ai" if llm_available() else "standard",
    }


@app.get("/api/spec-options")
def spec_options():
    """Allowed chart types, aggregations and filter operators for the UI."""
    return {"charts": ALLOWED_CHARTS, "aggregations": ALLOWED_AGGS, "operators": ALLOWED_OPS}


# The frontend is mounted last so /api/... routes take priority.
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
