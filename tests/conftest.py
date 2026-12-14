import pytest

from backend.data_store import store

# Small dataset with one of everything: a missing value, a duplicate row, an outlier,
# a date column, a boolean column and a number stored as text.
CSV = (
    "id,category,date,value,flag\n"
    "1,A,2025-01-03,10,true\n"
    "2,B,2025-01-05,12,false\n"
    "3,A,2025-01-09,11,true\n"
    "4,C,2025-01-12,,true\n"
    "5,B,2025-01-15,13,false\n"
    "5,B,2025-01-15,13,false\n"
    "6,A,2025-01-18,9,true\n"
    "7,C,2025-01-21,10,false\n"
    "8,A,2025-01-24,500,true\n"
).encode()


@pytest.fixture(autouse=True)
def clean_store():
    """Every test starts with no dataset."""
    store.reset()
    yield
    store.reset()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient    # imported here so module tests run without FastAPI
    from backend.main import app
    return TestClient(app)


@pytest.fixture
def loaded(client):
    r = client.post("/api/data/upload", files={"file": ("sample.csv", CSV, "text/csv")})
    assert r.status_code == 200, r.text
    return client
