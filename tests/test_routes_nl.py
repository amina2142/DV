"""Text-to-chart route through the real web app (uses the `client` and `loaded` fixtures of conftest.py).

The sample file of conftest.py has the columns id, category, date, value, flag.
"""
import json

import pytest

SECRET = "fake--FAKE-KEY-FOR-TESTS"


@pytest.fixture(autouse=True)
def standard_engine(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)     # the tests must not depend on the grader's key


def ask(client, text):
    return client.post("/api/text-to-chart", json={"text": text})


def test_no_dataset_is_a_plain_400(client):
    r = ask(client, "bar chart of average value by category")
    assert r.status_code == 400 and "No dataset" in r.json()["detail"]


def test_a_sentence_gives_a_valid_spec_and_the_spec_can_be_drawn(loaded):
    r = ask(loaded, "bar chart of average value by category")
    assert r.status_code == 200
    body = r.json()
    assert body["engine"] == "standard" and body["ai_failed"] is False
    assert body["result"]["ok"] and body["result"]["sentence"] == "Bar chart of average value by category"
    chart = loaded.post("/api/chart", json={"spec": body["result"]["spec"], "theme": "dark"})
    assert chart.status_code == 200 and chart.json()["figure"]["data"]


@pytest.mark.parametrize("text", ["histogram of value", "scatter of value vs id", "box plot of value by category",
                                  "correlation heatmap", "pie chart of count of value by flag",
                                  "line chart of average value by date"])
def test_each_pattern_draws_on_the_sample_file(loaded, text):
    body = ask(loaded, text).json()
    assert body["result"]["ok"], body["result"]["message"]
    assert loaded.post("/api/chart", json={"spec": body["result"]["spec"], "theme": "light"}).status_code == 200


@pytest.mark.parametrize("text", ["", "   ", "nonsense words", "bar chart of nothing by nowhere", "bar chart of", "x" * 5000])
def test_bad_sentences_are_200_with_ok_false_never_a_server_error(loaded, text):
    r = ask(loaded, text)
    assert r.status_code == 200
    assert r.json()["result"]["ok"] is False and r.json()["result"]["message"]


def test_did_you_mean_comes_back(loaded):
    body = ask(loaded, "bar chart of average valu by category").json()
    assert body["result"]["suggestion"] == "value"
    assert body["corrected_text"] == "bar chart of average value by category"


def test_a_key_that_cannot_be_used_falls_back_and_is_never_returned(loaded, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    r = ask(loaded, "bar chart of average value by category")
    assert r.status_code == 200 and r.json()["result"]["ok"]
    assert SECRET not in json.dumps(r.json())
    assert SECRET not in loaded.get("/api/health").text
