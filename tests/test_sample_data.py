"""The sample datasets exist and have the shape the demos rely on."""
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"


def test_education_sample():
    df = pd.read_csv(DATA / "education_students.csv")
    assert {"final_grade", "passed", "attendance_pct"} <= set(df.columns)
    assert df.isna().sum().sum() > 0          # has missing values on purpose
    assert df.duplicated().sum() >= 1         # has duplicates on purpose


def test_business_sample():
    df = pd.read_csv(DATA / "business_sales.csv")
    assert {"revenue", "region", "order_date"} <= set(df.columns)
    assert df.isna().sum().sum() > 0
    assert df.duplicated().sum() >= 1
