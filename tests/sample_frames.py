"""Small, hand-checkable DataFrames for the analytics tests.

Sales by Region (the missing Sales value is in region C):
    A: 100 + 200 + 100 = 400      B: 50 + 150 + 50 = 250      C: 300 (one value missing)
Rows with Year >= 2022: 5 rows, Sales total 800.
"""
import io

import pandas as pd

from backend.data_io import prepare_types

SALES_CSV = """Region,Year,Date,Sales,Qty,Flag
A,2021,2021-03-01,100,1,true
A,2022,2022-03-01,200,2,false
B,2021,2021-04-01,50,1,true
B,2022,2022-04-01,150,3,true
C,2021,2021-05-01,,2,false
C,2022,2022-05-01,300,4,false
A,2022,2022-06-01,100,1,true
B,2022,2022-07-01,50,1,false
"""


def sales():
    """(DataFrame, types) exactly as the import page would produce them."""
    return prepare_types(pd.read_csv(io.StringIO(SALES_CSV)))
