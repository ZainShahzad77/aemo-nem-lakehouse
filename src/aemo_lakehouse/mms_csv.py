"""Read AEMO "MMS" CSV files, where one file holds several tables.

Every line starts with a record type in column 1:

    C,NEMP.WORLD,DISPATCHIS,...                      <- C = comment / file header or footer
    I,DISPATCH,PRICE,5,SETTLEMENTDATE,RUNNO,...      <- I = column names for the next table
    D,DISPATCH,PRICE,5,"2026/12/21 08:50:00",1,...   <- D = a data row for that table

Columns 2-4 of I and D rows say which table the row belongs to:
report name (DISPATCH), sub-report (PRICE) and schema version (5).
So DISPATCH + PRICE is the DISPATCHPRICE table in the MMS data model and
DISPATCH + REGIONSUM is DISPATCHREGIONSUM.

That is why bronze keeps every line as raw text: an ordinary CSV reader
assumes one header and one table per file, which isn't true here.
This pure-Python version is for local exploration and tests; the Spark
version of the same logic lives in the bronze and silver notebooks.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict


def parse_mms(text: str) -> dict[str, list[dict[str, str]]]:
    """Return {"DISPATCH_PRICE": [ {col: value, ...}, ... ], ...}."""
    tables: dict[str, list[dict[str, str]]] = defaultdict(list)
    headers: dict[str, list[str]] = {}
    for row in csv.reader(io.StringIO(text)):
        if not row:
            continue
        kind = row[0]
        if kind == "I":
            headers[f"{row[1]}_{row[2]}"] = row[4:]
        elif kind == "D":
            key = f"{row[1]}_{row[2]}"
            cols = headers.get(key)
            if cols is None:
                raise ValueError(f"data row for {key} appears before its I header row")
            tables[key].append(dict(zip(cols, row[4:])))
    return dict(tables)
