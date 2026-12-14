"""The report routes through the real web app (save, load, export).

Needs FastAPI and httpx, like the other API tests. Uses the `loaded` fixture of conftest.py
(a small dataset with columns id, category, date, value, flag).
"""
import json

GOOD = {"chart": "bar", "category": "category", "value": "value", "aggregation": "sum", "filters": []}
BAD = {"chart": "bar", "category": "no_such_column", "value": "value", "aggregation": "sum", "filters": []}


def add(client, spec=GOOD):
    r = client.post("/api/report/charts", json={"spec": spec})
    assert r.status_code == 200, r.text


def upload(client, content, name="report.json"):
    data = content if isinstance(content, bytes) else json.dumps(content).encode()
    return client.post("/api/report/load", files={"file": (name, data, "application/json")})


# ---- save -------------------------------------------------------------------------------------
def test_save_needs_a_chart(loaded):
    r = loaded.post("/api/report/save", json={"title": "T", "columns": 2})
    assert r.status_code == 400 and "no charts" in r.json()["detail"]


def test_save_downloads_the_settings_only(loaded):
    add(loaded)
    r = loaded.post("/api/report/save", json={"title": "Sales report", "columns": 1})
    assert r.status_code == 200
    assert 'filename="Sales_report.json"' in r.headers["content-disposition"]
    config = r.json()
    assert config["version"] == 1 and config["title"] == "Sales report" and config["layout"] == {"columns": 1}
    assert len(config["charts"]) == 1 and config["charts"][0]["chart"] == "bar"
    assert set(config) == {"version", "title", "layout", "charts"}      # settings only: no dataset, theme or filters


# ---- load -------------------------------------------------------------------------------------
def test_save_then_load_round_trip(loaded):
    add(loaded)
    saved = loaded.post("/api/report/save", json={"title": "Round trip", "columns": 1}).content
    loaded.delete("/api/report/charts/0")
    assert loaded.get("/api/report").json()["charts"] == []
    result = upload(loaded, saved).json()
    assert (result["title"], result["columns"], result["loaded"], result["skipped"]) == ("Round trip", 1, 1, [])
    assert len(loaded.get("/api/report").json()["charts"]) == 1


def test_load_skips_charts_that_do_not_fit_the_dataset(loaded):
    file = {"version": 1, "title": "Mixed", "layout": {"columns": 2}, "charts": [GOOD, BAD]}
    result = upload(loaded, file).json()
    assert result["loaded"] == 1 and len(result["skipped"]) == 1
    assert result["skipped"][0]["position"] == 2 and result["skipped"][0]["message"]


def test_load_refuses_other_files_and_keeps_the_report(loaded):
    add(loaded)
    for content in (b"id,category\n1,A\n", {"hello": "world"}, {"version": 99, "charts": []}):
        r = upload(loaded, content)
        assert r.status_code == 400 and "not a PyBI Studio report" in r.json()["detail"]
    assert len(loaded.get("/api/report").json()["charts"]) == 1


def test_load_without_a_dataset_gives_a_message(client):
    r = upload(client, {"version": 1, "charts": []})
    assert r.status_code == 400 and "No dataset" in r.json()["detail"]


# ---- export -------------------------------------------------------------------------------------
def test_export_needs_a_chart(loaded):
    r = loaded.post("/api/report/export", json={"title": "T"})
    assert r.status_code == 400 and "no charts" in r.json()["detail"]


def test_export_is_a_standalone_html_page(loaded):
    add(loaded)
    r = loaded.post("/api/report/export", json={"title": "My <report>", "columns": 2, "theme": "light"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert 'filename="My_report.html"' in r.headers["content-disposition"]
    page = r.text
    assert "<title>My &lt;report&gt;</title>" in page and "Plotly.newPlot" in page and "sample.csv" in page


def test_export_uses_the_dashboard_filters(loaded):
    add(loaded)
    all_rows = loaded.post("/api/report/export", json={"title": "T"}).text
    one_group = loaded.post("/api/report/export", json={
        "title": "T", "filters": [{"column": "category", "values": ["A"]}]}).text
    assert "9 rows" in all_rows and "4 rows" in one_group          # the sample has 9 rows, 4 of them in category A


def test_export_with_a_bad_filter_gives_a_message(loaded):
    add(loaded)
    r = loaded.post("/api/report/export", json={"title": "T", "filters": [{"column": "nope", "values": ["A"]}]})
    assert r.status_code == 400 and r.json()["detail"]
