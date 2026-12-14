"""Creates the two small sample datasets used to demonstrate that the app works
on different domains. Run from the project folder:  python data/make_samples.py

The app itself never reads these files specially: they are loaded through the
normal Data Import page like any other file. The fixed seed makes the output
reproducible. Some missing values and duplicate rows are added on purpose, so
the cleaning tools have something to find.
"""
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
rng = np.random.default_rng(42)


def make_education(n=300) -> pd.DataFrame:
    """Students: grades and attendance (pass/fail classification, grade regression)."""
    study_hours = rng.normal(10, 4, n).clip(0, 25).round(1)
    attendance = (60 + study_hours * 1.5 + rng.normal(0, 8, n)).clip(30, 100).round(1)
    midterm = (35 + study_hours * 2.2 + rng.normal(0, 8, n)).clip(0, 100).round(1)
    final = (0.6 * midterm + 0.2 * attendance + 4 * rng.normal(0, 3, n) + 8).clip(0, 100).round(1)
    df = pd.DataFrame({
        "student_id": np.arange(1, n + 1),
        "class": rng.choice(["Class A", "Class B", "Class C", "Class D"], n),
        "gender": rng.choice(["F", "M"], n),
        "study_hours_per_week": study_hours,
        "attendance_pct": attendance,
        "midterm_grade": midterm,
        "final_grade": final,
        "passed": final >= 50,
        "exam_date": pd.to_datetime("2025-06-01") + pd.to_timedelta(rng.integers(0, 20, n), unit="D"),
    })
    df["exam_date"] = df["exam_date"].dt.strftime("%Y-%m-%d")
    df.loc[rng.choice(n, 12, replace=False), "attendance_pct"] = np.nan   # missing values
    df.loc[rng.choice(n, 8, replace=False), "midterm_grade"] = np.nan
    return pd.concat([df, df.iloc[:3]], ignore_index=True)                # 3 exact duplicates


def make_business(n=600) -> pd.DataFrame:
    """Sales orders: revenue, trends, categories (revenue regression, returned classification)."""
    product = rng.choice(["Laptop", "Phone", "Tablet", "Headset", "Monitor"], n)
    price = pd.Series(product).map({"Laptop": 900, "Phone": 600, "Tablet": 350,
                                    "Headset": 80, "Monitor": 220}).to_numpy()
    quantity = rng.integers(1, 8, n)
    discount = rng.choice([0, 0.05, 0.1, 0.2], n, p=[0.5, 0.2, 0.2, 0.1])
    df = pd.DataFrame({
        "order_id": np.arange(1001, 1001 + n),
        "order_date": (pd.to_datetime("2024-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")
                       ).strftime("%Y-%m-%d"),
        "region": rng.choice(["North", "South", "East", "West"], n),
        "product": product,
        "quantity": quantity,
        "unit_price": price,
        "discount": discount,
        "revenue": (price * quantity * (1 - discount)).round(2),
        "returned": rng.random(n) < 0.08,
    })
    df.loc[rng.choice(n, 15, replace=False), "region"] = np.nan
    df.loc[rng.choice(n, 10, replace=False), "discount"] = np.nan
    return pd.concat([df, df.iloc[:4]], ignore_index=True)


if __name__ == "__main__":
    make_education().to_csv(OUT / "education_students.csv", index=False)
    make_business().to_csv(OUT / "business_sales.csv", index=False)
    print("Wrote education_students.csv and business_sales.csv in", OUT)
