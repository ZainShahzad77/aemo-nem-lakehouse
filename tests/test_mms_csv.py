import os

import pytest

from aemo_lakehouse.mms_csv import parse_mms

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "sample_dispatchis.CSV")


def test_sample_has_price_and_regionsum_for_all_five_regions():
    with open(FIXTURE, encoding="utf-8") as fh:
        tables = parse_mms(fh.read())
    regions = {"NSW1", "QLD1", "SA1", "TAS1", "VIC1"}
    assert {r["REGIONID"] for r in tables["DISPATCH_PRICE"]} >= regions
    assert {r["REGIONID"] for r in tables["DISPATCH_REGIONSUM"]} >= regions
    assert all("RRP" in r for r in tables["DISPATCH_PRICE"])
    assert all("TOTALDEMAND" in r for r in tables["DISPATCH_REGIONSUM"])


def test_data_row_before_header_is_an_error():
    with pytest.raises(ValueError):
        parse_mms("D,DISPATCH,PRICE,5,x\n")
