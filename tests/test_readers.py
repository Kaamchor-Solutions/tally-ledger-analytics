"""Round trip per reader: write the contract out in each format, read it back, compare."""
import copy

import pytest
from conftest import small_ledgers, strip_pages

from tally_ledger_analytics.config import load_config
from tally_ledger_analytics.contract import balance_check, finish, validate
from tally_ledger_analytics.ingest import read
from tally_ledger_analytics.ingest.tabular import read_csv
from tally_ledger_analytics.ingest.tally_xml import read_xml


@pytest.fixture(params=["small", "sample"])
def ledgers(request, sample_ledgers):
    return small_ledgers() if request.param == "small" else sample_ledgers


def _rt(ledgers, path, cfg=None):
    got = read(path, cfg or load_config())
    validate(got)
    assert all(ok for *_, ok in balance_check(got))
    return got


def test_csv_round_trip(ledgers, sample_module, tmp_path):
    p = tmp_path / "x.csv"
    sample_module.write_csv(ledgers, p)
    assert _rt(ledgers, p) == ledgers


def test_xlsx_round_trip(ledgers, sample_module, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    import csv

    c = tmp_path / "x.csv"
    sample_module.write_csv(ledgers, c)
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in csv.reader(c.read_text().splitlines()):
        ws.append(row)
    p = tmp_path / "x.xlsx"
    wb.save(p)
    assert _rt(ledgers, p) == ledgers


def test_xml_round_trip(ledgers, sample_module, tmp_path):
    p = tmp_path / "x.xml"
    sample_module.write_xml(ledgers, p, {"Computer & Office Equipment": "Office Equipment"},
                            {"Office Equipment": "Fixed Assets"})
    assert _rt(ledgers, p) == ledgers


def test_pdf_round_trip(ledgers, sample_module, tmp_path):
    pytest.importorskip("pymupdf")
    p = tmp_path / "x.pdf"
    sample_module.write_pdf(ledgers, p)
    got = _rt(ledgers, p)
    assert strip_pages(got) == strip_pages(ledgers)
    assert all(e["page"] >= 1 for x in got for e in x["entries"])
    assert len(got[0]["pages"]) >= 1


def test_committed_examples_match_the_generator(sample_ledgers, sample_module, tmp_path):
    from pathlib import Path

    ex = Path(__file__).resolve().parent.parent / "examples"
    sample_module.write_csv(sample_ledgers, tmp_path / "s.csv")
    sample_module.write_xml(sample_ledgers, tmp_path / "s.xml", sample_module.LEDGERS, sample_module.GROUPS)
    assert (tmp_path / "s.csv").read_text() == (ex / "sample.csv").read_text()
    assert (tmp_path / "s.xml").read_text() == (ex / "sample.xml").read_text()
    import json

    assert json.loads((ex / "sample.entries.json").read_text()) == sample_ledgers


def test_csv_column_mapping_and_signed_amounts(tmp_path):
    p = tmp_path / "one.csv"
    p.write_text("Company\n\nVoucher Date;Party Name;Voucher Type;Voucher Number;Amount;Dr/Cr\n"
                 "03/04/2025;Bluegate Logistics;Purchase;F-1;1,200.00;Dr\n"
                 ";Bluegate Logistics;Debit Note;DN-1;200.00;Cr\n")
    got = finish(read_csv(p, {"ledger": "Freight Inward", "columns": {"party": "Party Name"}}))
    (led,) = got
    assert led["name"] == "Freight Inward" and led["net"] == 1000.0
    assert led["entries"][1]["date"] == "2025-04-03"  # a row with no date takes the date above
    assert [e["side"] for e in led["entries"]] == ["Cr", "Dr"]


def test_csv_without_header_is_an_error(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("a,b,c\n1,2,3\n")
    with pytest.raises(ValueError, match="no header row"):
        read_csv(p)


def test_xml_reader_handles_tally_quirks(tmp_path):
    p = tmp_path / "t.xml"
    p.write_bytes(("""<?xml version="1.0" encoding="utf-16"?>
<ENVELOPE><BODY><IMPORTDATA><REQUESTDATA>
<TALLYMESSAGE><GROUP NAME="Shop Costs"><PARENT>Indirect Expenses</PARENT></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="Shop Rent"><PARENT>Shop Costs</PARENT><OPENINGBALANCE>-500.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="Bank"><PARENT>Bank Accounts</PARENT></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="Stock Purchases"><PARENT>Purchase Accounts</PARENT></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><VOUCHER VCHTYPE="Payment"><DATE>20250405</DATE><VOUCHERNUMBER>7</VOUCHERNUMBER>
 <NARRATION>Rent for April&#4;</NARRATION>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Shop Rent</LEDGERNAME><AMOUNT>-10000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Bank</LEDGERNAME><AMOUNT>10000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER></TALLYMESSAGE>
<TALLYMESSAGE><VOUCHER VCHTYPE="Payment"><DATE>20250406</DATE><ISCANCELLED>Yes</ISCANCELLED>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Shop Rent</LEDGERNAME><AMOUNT>-99.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER></TALLYMESSAGE>
<TALLYMESSAGE><VOUCHER VCHTYPE="Purchase"><DATE>20250407</DATE><VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
 <VOUCHERNUMBER>P/1</VOUCHERNUMBER><PARTYLEDGERNAME>Quayside Supply Co</PARTYLEDGERNAME>
 <LEDGERENTRIES.LIST><LEDGERNAME>Quayside Supply Co</LEDGERNAME><AMOUNT>2360.00</AMOUNT></LEDGERENTRIES.LIST>
 <ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>Widget</STOCKITEMNAME>
  <ACCOUNTINGALLOCATIONS.LIST><LEDGERNAME>Stock Purchases</LEDGERNAME><AMOUNT>-2360.00</AMOUNT></ACCOUNTINGALLOCATIONS.LIST>
 </ALLINVENTORYENTRIES.LIST>
</VOUCHER></TALLYMESSAGE>
</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>""").encode("utf-16"))
    got = finish(read_xml(p, load_config()["ingest"]))
    by = {x["name"]: x for x in got}
    assert set(by) == {"Shop Rent", "Stock Purchases"}  # Bank is not an expense ledger
    rent = by["Shop Rent"]
    assert rent["opening"] == 500.0 and rent["net"] == 10500.0 and len(rent["entries"]) == 1
    assert rent["entries"][0] == {"date": "2025-04-05", "side": "Cr", "party": "Bank", "vtype": "Payment",
                                  "vch": "7", "debit": 10000.0, "credit": 0.0, "narration": "Rent for April"}
    (e,) = by["Stock Purchases"]["entries"]
    assert e["party"] == "Quayside Supply Co" and e["debit"] == 2360.0 and e["vtype"] == "Purchase"


def test_pdf_layout_is_configurable(sample_module, tmp_path):
    pytest.importorskip("pymupdf")
    from tally_ledger_analytics.ingest.pdf import read_pdf

    led = small_ledgers()[:1]
    p = tmp_path / "x.pdf"
    sample_module.write_pdf(led, p)
    # move the Cr/Dr marker column: no entry is found any more, so the balance check fails
    wrong = finish(read_pdf(p, {"normal": {"marker_x": 300}}))
    assert not all(ok for *_, ok in balance_check(wrong))
    right = finish(read_pdf(p, {}))
    assert strip_pages(right) == strip_pages(led)


def test_unknown_extension(tmp_path):
    p = tmp_path / "x.ods"
    p.write_text("")
    with pytest.raises(ValueError, match="unknown format"):
        read(p, load_config())


def test_small_fixture_is_valid():
    led = copy.deepcopy(small_ledgers())
    validate(led)
