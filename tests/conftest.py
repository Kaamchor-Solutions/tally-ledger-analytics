import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load_sample_module():
    spec = importlib.util.spec_from_file_location("make_sample", ROOT / "scripts" / "make_sample.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


make_sample = _load_sample_module()


@pytest.fixture(scope="session")
def sample_module():
    return make_sample


@pytest.fixture(scope="session")
def _sample_ledgers():
    return make_sample.generate()


@pytest.fixture
def sample_ledgers(_sample_ledgers):
    return copy.deepcopy(_sample_ledgers)


@pytest.fixture(scope="session")
def _cfg():
    from tally_ledger_analytics.config import load_config

    return load_config(ROOT / "config.yaml")


@pytest.fixture
def cfg(_cfg):
    return copy.deepcopy(_cfg)


@pytest.fixture(scope="session")
def sample_data(_sample_ledgers, _cfg):
    from tally_ledger_analytics.analyze import analyze

    return analyze(copy.deepcopy(_sample_ledgers), copy.deepcopy(_cfg))


def strip_pages(ledgers):
    """Ledgers without the PDF-only page fields, for comparing readers."""
    return [{**{k: v for k, v in led.items() if k not in ("pages", "entries")},
             "entries": [{k: v for k, v in e.items() if k != "page"} for e in led["entries"]]} for led in ledgers]


def small_ledgers():
    """A tiny hand-made set covering the edge cases each reader must keep."""
    from tally_ledger_analytics.contract import finish

    led = [
        {"name": "Freight Inward", "opening": 1250.0, "closing": None, "closing_side": None, "entries": [
            {"date": "2025-04-02", "side": "Cr", "party": "Bluegate Logistics", "vtype": "Purchase", "vch": "F-1",
             "debit": 12400.0, "credit": 0.0},
            {"date": "2025-04-02", "side": "Cr",
             "party": "A Very Long Transport Company Name That Wraps Onto Two Lines Ltd", "vtype": "Journal",
             "vch": "J-7", "debit": 3150.5, "credit": 0.0},
            {"date": "2025-05-19", "side": "Dr", "party": "Bluegate Logistics", "vtype": "Debit Note", "vch": "DN-1",
             "debit": 0.0, "credit": 400.0},
            {"date": "2025-06-30", "side": "Cr", "party": "(no name)", "vtype": "Journal", "vch": "J-9",
             "debit": 999.99, "credit": 0.0},
        ]},
        {"name": "Discount Received & Rebates", "opening": -300.0, "closing": None, "closing_side": None, "entries": [
            {"date": "2025-07-01", "side": "Dr", "party": "Northwind Packaging", "vtype": "Journal", "vch": "J-11",
             "debit": 0.0, "credit": 1500.0},
        ]},
        {"name": "Office Expenses", "opening": 0.0, "closing": None, "closing_side": None, "entries": [
            {"date": "2025-08-14", "side": "Cr", "party": "Cash", "vtype": "Payment", "vch": "PY-1", "debit": 840.0,
             "credit": 0.0, "narration": "Being tea and snacks for the visiting auditors"},
            {"date": "2025-08-20", "side": "Cr", "party": "Harbor Office Supplies", "vtype": "Purchase", "vch": "P-3",
             "debit": 2300.0, "credit": 0.0,
             "narration": "A long narration that goes on for a while so that the printer has to wrap it onto "
                          "a second line under the entry"},
        ]},
    ]
    finish(led)
    for x in led:
        net = x["net"]
        x["closing"], x["closing_side"] = (abs(net), "Dr" if net > 0 else "Cr") if net else (None, None)
    return led
