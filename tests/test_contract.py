import json
from pathlib import Path

import pytest
from conftest import small_ledgers

from tally_ledger_analytics import contract

BAD = [
    {},
    [{"name": "x"}],
    [{"name": "", "opening": 0, "closing": None, "closing_side": None, "net": 0, "entries": []}],
    [{"name": "x", "opening": 0, "closing": None, "closing_side": "Up", "net": 0, "entries": []}],
    [{"name": "x", "opening": 0, "closing": None, "closing_side": None, "net": 0, "entries": [
        {"date": "01-04-2025", "side": "Cr", "party": "p", "vtype": "J", "vch": "", "debit": 1, "credit": 0}]}],
    [{"name": "x", "opening": 0, "closing": None, "closing_side": None, "net": 0, "entries": [
        {"date": "2025-04-01", "side": "Cr", "party": "p", "vtype": "J", "vch": "", "debit": -1, "credit": 0}]}],
    [{"name": "x", "opening": 0, "closing": None, "closing_side": None, "net": 0, "extra": 1, "entries": []}],
]


def test_published_schema_is_the_bundled_one():
    root = Path(__file__).resolve().parent.parent / "schema" / "ledger-entries.schema.json"
    assert contract.schema() == json.loads(root.read_text())


@pytest.mark.parametrize("bad", BAD)
def test_hand_validator_and_jsonschema_agree(bad):
    assert contract.hand_validate(bad)
    with pytest.raises(contract.ContractError):
        contract.validate(bad)
    jsonschema = pytest.importorskip("jsonschema")
    assert list(jsonschema.Draft202012Validator(contract.schema()).iter_errors(bad))


def test_good_data_passes_both(sample_ledgers):
    for data in (sample_ledgers, small_ledgers()):
        assert contract.hand_validate(data) == []
        contract.validate(data)


def test_balance_check():
    led = small_ledgers()
    assert all(ok for *_, ok in contract.balance_check(led))
    led[0]["entries"].pop()
    contract.finish(led)
    assert not contract.balance_check(led)[0][3]
