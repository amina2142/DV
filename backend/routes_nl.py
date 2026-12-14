"""Route for text-to-chart (Session 8).

Thin: the work is done by backend/nl_chart/router.py. A normal `def` route (not `async def`),
because the AI call in Session 9 blocks; FastAPI runs normal routes in a thread pool.
A request that cannot be understood is NOT an HTTP error: it is a normal answer with ok = false
and a plain message. Only "no dataset loaded" is a 400 (DataError from the store).
"""
from fastapi import APIRouter
from pydantic import BaseModel

from backend.data_store import store
from backend.nl_chart.router import interpret

router = APIRouter(prefix="/api")


class TextToChartRequest(BaseModel):
    text: str = ""


@router.post("/text-to-chart")
def text_to_chart(body: TextToChartRequest):
    """Interpret a sentence against the columns of the cleaned data. The data rows are never used."""
    _, types = store.view("cleaned")
    return interpret(body.text, dict(types))
