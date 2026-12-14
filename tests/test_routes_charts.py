"""Tests for the chart, KPI, filter and report routes (through the real web app).

Needs fastapi and httpx (both are in requirements.txt). Each test uploads a tiny CSV, so these
tests do not depend on fixtures from the earlier sessions.
"""
import pytest
from fastapi.testclient import TestClient

from backend.data_store import store
from backend.main import app
from backend.report_store import report

CSV = (b"Group,Score,Year\n"
       b"A,10,2021\nB,20,2022\nA,30,2022\nC,40,2023\nB,50,2023\n")

BAR = {"chart": "bar", "category": "Group", "value": "Score", "aggregation": "sum", "filters": []}


@pytest.fixture
def client():
    store.reset()
    report.clear()
    c = TestClient(app)
    r = c.post("/api/data/upload", files={"file": ("small.csv", CSV, "text/csv")})
    assert r.status_code == 200
    yield c
    store.reset()
    report.clear()


def test_filter_options_lists_columns_with_types(client):
    options = client.get("/api/filters/options").json()
    assert [(c["name"], c["type"]) for c in options] == [
        ("Group", "categorical"), ("Score", "numeric"), ("Year", "numeric")]


def test_chart_route_returns_a_plotly_figure(client):
    r = client.post("/api/chart", json={"spec": BAR, "theme": "light"})
    assert r.status_code == 200
    body = r.json()
    assert body["figure"]["data"][0]["type"] == "bar" and body["rows_used"] == 5


def test_chart_route_explains_a_bad_spec(client):
    spec = {**BAR, "category": "Nope"}
    r = client.post("/api/chart", json={"spec": spec})
    assert r.status_code == 400 and "Nope" in r.json()["detail"]


def test_kpi_route_follows_filters(client):
    r = client.post("/api/kpis", json={"column": "Score", "filters": [{"column": "Group", "values": ["A", "B"]}]})
    k = r.json()
    assert (k["records"], k["total_records"], k["sum"]) == (4, 5, 110)


def test_kpi_route_with_an_unknown_column_is_a_plain_error(client):
    r = client.post("/api/kpis", json={"column": "Nope"})
    assert r.status_code == 400


def test_filtered_export_returns_only_matching_rows(client):
    flt = '[{"column": "Year", "min": 2023}]'
    r = client.get("/api/filtered/export", params={"filters": flt})
    assert r.status_code == 200 and "small_filtered.csv" in r.headers["content-disposition"]
    assert len(r.content.decode("utf-8-sig").strip().splitlines()) == 3        # header + 2 rows


def test_filtered_export_rejects_unreadable_filters(client):
    assert client.get("/api/filtered/export", params={"filters": "oops"}).status_code == 400


def test_report_add_list_move_replace_remove(client):
    assert client.post("/api/report/charts", json={"spec": BAR}).json() == {"count": 1}
    assert client.post("/api/report/charts", json={"spec": {"chart": "histogram", "value": "Score"}}).json()["count"] == 2
    assert [c["chart"] for c in client.get("/api/report").json()["charts"]] == ["bar", "histogram"]

    moved = client.post("/api/report/charts/1/move", json={"direction": "up"}).json()["charts"]
    assert [c["chart"] for c in moved] == ["histogram", "bar"]

    assert client.put("/api/report/charts/0", json={"spec": {"chart": "box", "value": "Score"}}).status_code == 200
    assert client.delete("/api/report/charts/1").json() == {"count": 1}
    assert client.delete("/api/report/charts/5").status_code == 400


def test_report_rejects_an_invalid_chart(client):
    r = client.post("/api/report/charts", json={"spec": {"chart": "pie", "category": "Score", "value": "Score"}})
    assert r.status_code == 400
    assert client.get("/api/report").json()["charts"] == []


def test_report_render_applies_dashboard_filters(client):
    client.post("/api/report/charts", json={"spec": BAR})
    r = client.post("/api/report/render", json={"theme": "dark", "filters": [{"column": "Group", "values": ["A"]}]})
    item = r.json()["charts"][0]
    assert item["ok"] and item["chart"]["rows_used"] == 2


def test_uploading_a_new_file_clears_the_report(client):
    client.post("/api/report/charts", json={"spec": BAR})
    client.post("/api/data/upload", files={"file": ("other.csv", CSV, "text/csv")})
    assert client.get("/api/report").json()["charts"] == []


def test_routes_need_a_dataset():
    store.reset()
    report.clear()
    c = TestClient(app)
    assert c.get("/api/filters/options").status_code == 400
    assert c.post("/api/report/render", json={}).status_code == 400
