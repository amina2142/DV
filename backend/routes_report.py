"""Routes for saving, loading and exporting the report (Session 5).

Routes stay thin: the work is done by report_io.py and dashboard.py.
Problems the user can fix raise DataError, which main.py turns into a 400 message.
Normal `def` routes (not async), so FastAPI runs them in a thread pool.
"""
import json

from fastapi import APIRouter, Response, UploadFile
from pydantic import BaseModel

from backend import dashboard, report_io
from backend.data_io import DataError
from backend.data_store import store
from backend.report_store import report

router = APIRouter(prefix="/api")


class SaveBody(BaseModel):
    title: str = ""
    columns: int = 2


class ExportBody(BaseModel):
    title: str = ""
    columns: int = 2
    theme: str = "dark"
    filters: list = []        # the Dashboard filters when exporting from the Dashboard; none from the Report Builder


def _attachment(content, media_type, filename):
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/report/save")
def report_save(body: SaveBody):
    """The report as a JSON file (settings only, no data)."""
    store.require()
    specs = report.list()
    if not specs:
        raise DataError("The report has no charts yet. Add a chart first.")
    config = report_io.build_config(body.title, body.columns, specs)
    content = json.dumps(config, indent=2).encode("utf-8")
    return _attachment(content, "application/json", report_io.safe_filename(body.title, "json"))


@router.post("/report/load")
def report_load(file: UploadFile):
    """Replace the report by the charts of a saved file. Charts that do not fit the current
    dataset are skipped and listed in the answer."""
    _, types = store.view("cleaned")
    raw = report_io.parse_report_file(file.file.read(report_io.MAX_FILE_BYTES + 1))
    return report_io.load_config(raw, report, dict(types))


@router.post("/report/export")
def report_export(body: ExportBody):
    """One standalone HTML page with the report's charts."""
    df, types = store.view("cleaned")
    specs = report.list()
    if not specs:
        raise DataError("The report has no charts yet. Add a chart first.")
    results = dashboard.render_report(df, types, specs, body.filters, body.theme)
    page = report_io.export_html(body.title, body.columns, results, body.theme,
                                 store.meta["name"], report_io.read_plotly_js())
    return _attachment(page.encode("utf-8"), "text/html; charset=utf-8",
                       report_io.safe_filename(body.title, "html"))
