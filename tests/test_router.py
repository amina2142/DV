"""Tests for the text-to-chart router (backend/nl_chart/router.py). The AI is always mocked."""
import json
import logging

import pytest

from backend.nl_chart import router

COLUMNS = {"Region": "categorical", "Year": "numeric", "Date": "datetime",
           "Sales": "numeric", "Qty": "numeric", "Flag": "boolean"}
SENTENCE = "bar chart of average Sales by Region"
AI_SPEC = {"chart": "pie", "category": "Region", "value": "Sales", "aggregation": "sum"}


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(router, "llm_available", lambda: False)


@pytest.fixture
def with_key(monkeypatch):
    """A key is 'set' and the AI function is replaceable: tests assign router.ask_gemini."""
    monkeypatch.setattr(router, "llm_available", lambda: True)
    monkeypatch.setattr(router, "ask_gemini", lambda text, columns: None, raising=False)


def ask(monkeypatch, answer):
    monkeypatch.setattr(router, "ask_gemini", lambda text, columns: answer, raising=False)


# ---- no key -> standard parser --------------------------------------------------------------------------------
def test_no_key_uses_the_standard_parser(no_key):
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["engine"] == "standard" and out["ai_failed"] is False
    assert out["result"]["ok"] and out["result"]["sentence"] == "Bar chart of average Sales by Region"


def test_ai_is_never_called_without_a_key(no_key, monkeypatch):
    def boom(text, columns):
        raise AssertionError("ask_gemini must not be called without a key")
    monkeypatch.setattr(router, "ask_gemini", boom, raising=False)
    assert router.interpret(SENTENCE, COLUMNS)["result"]["ok"]


def test_without_llm_client_a_key_changes_nothing(monkeypatch):
    monkeypatch.setattr(router, "llm_available", lambda: True)
    monkeypatch.setattr(router, "ask_gemini", None, raising=False)         # Session 9 not built yet
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["engine"] == "standard" and out["ai_failed"] is False and out["result"]["ok"]


# ---- key set ---------------------------------------------------------------------------------------------------
def test_valid_ai_spec_is_used(with_key, monkeypatch):
    ask(monkeypatch, AI_SPEC)
    out = router.interpret("whatever I typed", COLUMNS)
    assert out["engine"] == "ai" and out["ai_failed"] is False
    assert out["result"]["spec"]["chart"] == "pie"


def test_ai_returning_none_falls_back_to_rules(with_key):
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["engine"] == "standard" and out["ai_failed"] is True and out["result"]["ok"]


def test_ai_spec_with_an_invented_column_is_rejected_and_rules_take_over(with_key, monkeypatch):
    ask(monkeypatch, {"chart": "bar", "category": "Nowhere", "value": "Sales"})
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["engine"] == "standard" and out["ai_failed"] is True and out["result"]["ok"]


@pytest.mark.parametrize("bad", [{}, "a string", 42, [], {"chart": 7}, {"chart": "bar"}, {"chart": "pie", "category": "Sales", "value": "Sales"}])
def test_malformed_ai_answers_never_raise(with_key, monkeypatch, bad):
    ask(monkeypatch, bad)
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["engine"] == "standard" and out["ai_failed"] is True and out["result"]["ok"]


def test_a_failing_ai_function_is_caught(with_key, monkeypatch):
    def boom(text, columns):
        raise RuntimeError("network down")
    monkeypatch.setattr(router, "ask_gemini", boom, raising=False)
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["result"]["ok"] is False and out["result"]["message"]       # a plain error, not an exception


def test_ai_failed_is_kept_when_the_rules_do_not_understand_either(with_key):
    out = router.interpret("hello there", COLUMNS)
    assert out["result"]["ok"] is False and out["ai_failed"] is True


# ---- bad input --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["", "   ", "\n\t", None, 123, "hello there", "asdf qwer", "sales by region"])
def test_empty_and_nonsense_give_a_plain_error(no_key, text):
    out = router.interpret(text, COLUMNS)
    r = out["result"]
    assert r["ok"] is False and r["spec"] is None and r["sentence"] is None
    assert "Try: bar chart of average Year by Region." in r["message"]      # built from this dataset's columns
    assert out["engine"] == "standard" and out["ai_failed"] is False


def test_a_failing_parser_still_returns_an_error_dict(no_key, monkeypatch):
    def boom(text, columns):
        raise ValueError("bug")
    monkeypatch.setattr(router, "rule_based_parse", boom)
    out = router.interpret(SENTENCE, COLUMNS)
    assert out["result"]["ok"] is False and "could not be interpreted" in out["result"]["message"]


def test_very_long_text_is_cut_not_crashed(no_key):
    out = router.interpret("bar chart of average Sales by Region " + "x" * 100_000, COLUMNS)
    assert isinstance(out["result"]["message"] or out["result"]["sentence"], str)


def test_no_dataset_columns_never_raise(no_key):
    for columns in ({}, None):
        out = router.interpret(SENTENCE, columns)
        assert out["result"]["ok"] is False


# ---- did you mean ---------------------------------------------------------------------------------------------------
def test_did_you_mean_offers_a_corrected_sentence_but_does_not_apply_it(no_key):
    out = router.interpret("bar chart of average Sale by Region", COLUMNS)
    assert out["result"]["ok"] is False and out["result"]["suggestion"] == "Sales"
    assert "Did you mean 'Sales'" in out["result"]["message"]
    assert out["corrected_text"] == "bar chart of average Sales by Region"
    assert router.interpret(out["corrected_text"], COLUMNS)["result"]["ok"]     # and the fix really works


def test_corrected_text_is_none_when_there_is_no_suggestion(no_key):
    out = router.interpret("bar chart of average Zzzzzz by Region", COLUMNS)
    assert out["result"]["ok"] is False and out["corrected_text"] is None


# ---- the example sentence ------------------------------------------------------------------------------------------------
def test_example_sentence_uses_real_columns():
    assert router.example_sentence(COLUMNS) == "Try: bar chart of average Year by Region."
    assert router.example_sentence({"Score": "numeric"}) == "Try: histogram of Score."
    assert router.example_sentence({"Day": "datetime"}) == "Try: bar chart of number of rows by Day."


# ---- the key never leaks ------------------------------------------------------------------------------------------------------
def test_the_key_never_appears_in_results_or_logs(monkeypatch, caplog):
    secret = "fake--FAKE-KEY-1234567890"
    monkeypatch.setenv("GEMINI_API_KEY", secret)           # real llm_available() now returns True
    monkeypatch.setattr(router, "ask_gemini", lambda text, columns: None, raising=False)
    caplog.set_level(logging.DEBUG)
    outputs = [router.interpret(t, COLUMNS) for t in (SENTENCE, "hello there", "", "bar chart of Sale by Region")]
    assert secret not in json.dumps(outputs)
    assert secret not in caplog.text
