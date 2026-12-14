"""Tests for config (key handling) and the hello endpoint."""
import pytest

from backend import config


def test_no_key_means_standard(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert config.get_gemini_key() is None
    assert config.llm_available() is False


def test_blank_key_counts_as_no_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "   ")
    assert config.llm_available() is False


def test_key_set_means_ai_available(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    assert config.llm_available() is True


def test_health_endpoint_never_returns_the_key(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")   # needed by FastAPI's TestClient
    from fastapi.testclient import TestClient
    from backend.main import app

    monkeypatch.setenv("GEMINI_API_KEY", "fake-secret-123")
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "engine": "ai"}
    assert "fake-secret-123" not in r.text


def test_frontend_is_served():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from backend.main import app

    r = TestClient(app).get("/")
    assert r.status_code == 200
    assert "PyBI Studio" in r.text
