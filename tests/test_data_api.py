"""Tests of the HTTP routes."""
from tests.conftest import CSV


def test_nothing_loaded(client):
    assert client.get("/api/data/info").json() == {"loaded": False}
    r = client.get("/api/data/rows")
    assert r.status_code == 400 and "Go to Data Import" in r.json()["detail"]


def test_upload_and_info(loaded):
    info = loaded.get("/api/data/info").json()
    assert info["loaded"] and info["rows"] == 9 and info["columns"] == 5
    assert info["name"] == "sample.csv" and info["delimiter"] == ","


def test_upload_bad_file_gives_message_not_500(client):
    r = client.post("/api/data/upload", files={"file": ("x.pdf", b"abc", "application/pdf")})
    assert r.status_code == 400 and "Unsupported" in r.json()["detail"]
    r = client.post("/api/data/upload", files={"file": ("x.csv", b"", "text/csv")})
    assert r.status_code == 400


def test_rows_preview_columns_have_types(loaded):
    r = loaded.get("/api/data/rows", params={"view": "original", "page_size": 6}).json()
    assert len(r["rows"]) == 6 and r["total"] == 9
    assert {c["name"]: c["type"] for c in r["columns"]}["date"] == "datetime"
    assert r["rows"][3][3] is None            # the missing value is null, not NaN


def test_change_type(loaded):
    r = loaded.patch("/api/data/types", json={"column": "id", "to": "categorical"})
    assert r.status_code == 200 and r.json()["cleaning_reset"] is False
    cols = loaded.get("/api/data/rows", params={"view": "original"}).json()["columns"]
    assert cols[0]["type"] == "categorical"
    assert loaded.patch("/api/data/types", json={"column": "zzz", "to": "numeric"}).status_code == 400


def test_clean_flow_with_undo_and_views(loaded):
    # preview does not change anything
    p = loaded.post("/api/clean/preview", json={"op": "remove_duplicates", "params": {}}).json()
    assert "1 duplicate row" in p["description"]
    assert loaded.get("/api/clean/log").json() == []

    step = loaded.post("/api/clean/apply", json={"op": "remove_duplicates", "params": {}}).json()
    loaded.post("/api/clean/apply", json={"op": "fill_missing",
                                          "params": {"column": "value", "strategy": "median"}})
    assert loaded.get("/api/data/info").json()["rows"] == 8
    prof_o = loaded.get("/api/clean/profile", params={"view": "original"}).json()["summary"]
    prof_c = loaded.get("/api/clean/profile", params={"view": "cleaned"}).json()["summary"]
    assert prof_o["duplicate_rows"] == 1 and prof_c["duplicate_rows"] == 0
    assert prof_o["missing_cells"] == 1 and prof_c["missing_cells"] == 0

    info = loaded.delete(f"/api/clean/steps/{step['id']}").json()
    assert info["rows"] == 9 and info["steps"] == 1
    assert loaded.delete("/api/clean/steps/999").status_code == 400


def test_clean_errors_are_messages(loaded):
    r = loaded.post("/api/clean/apply", json={"op": "fill_missing",
                                              "params": {"column": "category", "strategy": "mean"}})
    assert r.status_code == 400 and "numeric" in r.json()["detail"]
    assert loaded.post("/api/clean/apply", json={"op": "nope"}).status_code == 400


def test_column_stats_and_bad_view(loaded):
    s = loaded.get("/api/data/column", params={"name": "value"}).json()
    assert s["type"] == "numeric" and s["count"] == 8
    assert loaded.get("/api/data/column", params={"name": "zzz"}).status_code == 400
    assert loaded.get("/api/data/rows", params={"view": "banana"}).status_code == 400


def test_export_csv(loaded):
    loaded.post("/api/clean/apply", json={"op": "remove_duplicates", "params": {}})
    r = loaded.get("/api/data/export", params={"view": "cleaned"})
    assert r.status_code == 200 and "sample_cleaned.csv" in r.headers["content-disposition"]
    assert len(r.text.strip().splitlines()) == 9       # header + 8 rows
    orig = loaded.get("/api/data/export", params={"view": "original"})
    assert len(orig.text.strip().splitlines()) == 10


def test_new_upload_replaces_dataset_and_clears_log(loaded):
    loaded.post("/api/clean/apply", json={"op": "remove_duplicates", "params": {}})
    loaded.post("/api/data/upload", files={"file": ("b.csv", b"x,y\n1,2\n3,4\n", "text/csv")})
    info = loaded.get("/api/data/info").json()
    assert info["name"] == "b.csv" and info["rows"] == 2 and info["steps"] == 0
    assert loaded.get("/api/clean/log").json() == []
