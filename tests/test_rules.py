"""One test per rule, against the synthetic sample (which plants a case for each)."""
import copy

import pytest

from tally_ledger_analytics.analyze import analyze, financial_months


def flags(data, rule):
    return [f for f in data["flags"] if f["rule"] == rule]


def recs(data, f):
    return [data["recs"][i] for i in f["rec"]]


def led_name(data, r):
    return data["ledgers"][r[0]]["name"]


def test_exact_duplicate(sample_data):
    (f,) = flags(sample_data, "exact_duplicate")
    assert f["sev"] == "high" and "2 cases" in f["title"]
    rs = recs(sample_data, f)
    assert len(rs) == 4
    keys = {(r[0], r[1], r[2], r[3], r[4]) for r in rs}
    assert len(keys) == 2  # two pairs of identical entries
    assert f["amount"] == round(sum(r[3] for r in rs) / 2)


def test_same_party_day_amount(sample_data):
    (f,) = flags(sample_data, "same_party_day_amount")
    rs = recs(sample_data, f)
    assert {led_name(sample_data, r) for r in rs} == {"Packing Material"}
    assert len({r[4] for r in rs}) == 2 and len({(r[1], r[2], r[3]) for r in rs}) == 1
    assert "Northwind Packaging" in f["what"] and "17 September 2025" in f["what"]


def test_unnamed_party(sample_data):
    fs = {f["title"].split('"')[1]: f for f in flags(sample_data, "unnamed_party")}
    assert set(fs) == {"(no name)", "Cash", "Local Vendor"}
    assert "2 entries" in fs["(no name)"]["title"]
    assert all(f["sev"] == "medium" for f in fs.values())


def test_unnamed_party_threshold_makes_it_high(sample_ledgers, cfg):
    cfg["thresholds"]["placeholder_high_amount"] = 1000
    data = analyze(sample_ledgers, cfg)
    assert all(f["sev"] == "high" for f in flags(data, "unnamed_party"))


def test_monthly_spike(sample_data):
    (f,) = flags(sample_data, "monthly_spike")
    assert f["led"] == "Printing & Stationery" and f["month"] == "2025-08"
    assert "August 2025" in f["title"] and "Maple Print House" in f["what"] and "1,96,400" in f["what"]


def test_year_end_spike(sample_data):
    (f,) = flags(sample_data, "year_end_spike")
    assert f["led"] == "Repairs to Building" and "March 2026" in f["title"]
    assert "Fernhill Builders" in f["what"]


def test_year_end_not_repeated_when_monthly_spike_covers_it(sample_ledgers, cfg):
    # make Travelling's March a spike: monthly_spike flags it, year_end_spike must not repeat it
    trav = next(x for x in sample_ledgers if x["name"] == "Travelling Expenses")
    trav["entries"].append({"date": "2026-03-20", "side": "Cr", "party": "Atlas Travel Desk", "vtype": "Journal",
                            "vch": "J-9999", "debit": 400000.0, "credit": 0.0})
    data = analyze(sample_ledgers, cfg)
    assert [f["led"] for f in flags(data, "monthly_spike") if f["month"] == "2026-03"] == ["Travelling Expenses"]
    assert "Travelling Expenses" not in [f["led"] for f in flags(data, "year_end_spike")]


def test_reused_voucher(sample_data):
    (f,) = flags(sample_data, "reused_voucher")
    rs = recs(sample_data, f)
    assert len({r[4] for r in rs}) == 1 and len(rs) == 2
    assert {r[2] for r in rs} and f["sev"] == "low"


def test_copied_narration(sample_data):
    (f,) = flags(sample_data, "copied_narration")
    parties = {sample_data["parties"][r[2]] for r in recs(sample_data, f)}
    assert parties == {"Harbor Office Supplies", "Pinewood Traders"}
    assert "front office" in f["what"]


def test_vendor_concentration(sample_data):
    (f,) = flags(sample_data, "vendor_concentration")
    assert f["led"] == "Generator Diesel" and "Sunrise Fuel Station" in f["what"]
    assert "round thousands" in f["what"]


def test_vendor_concentration_respects_share(sample_ledgers, cfg):
    next(r for r in cfg["rules"] if r["type"] == "vendor_concentration")["min_share"] = 0.99
    assert not flags(analyze(sample_ledgers, cfg), "vendor_concentration")


def test_contract_repair_overlap(sample_data):
    (f,) = flags(sample_data, "contract_repair_overlap")
    assert f["title"].startswith("Forklift:") and f["amount"] == 168000
    assert "4 repair bills have exactly the same value" in f["what"]


def test_return_ratio(sample_data):
    (f,) = flags(sample_data, "return_ratio")
    assert f["led"] == "Purchases - Trading Goods" and f["amount"] == 22450
    assert "0.1" in f["title"]


def test_near_identical_bills(sample_data):
    (f,) = flags(sample_data, "near_identical_bills")
    assert "4 days apart" in f["title"] and "Kestrel & Co Chartered Accountants" in f["title"]
    assert f["amount"] == 117500


def test_every_rule_fires_once_on_the_sample(sample_data):
    from tally_ledger_analytics.rules import CONFIGURABLE, GENERIC

    fired = {f["rule"] for f in sample_data["flags"]}
    assert fired == set(GENERIC) | set(CONFIGURABLE)


def test_disabled_rules(sample_ledgers, cfg):
    cfg["disabled_rules"] = ["exact_duplicate", "return_ratio"]
    fired = {f["rule"] for f in analyze(sample_ledgers, cfg)["flags"]}
    assert "exact_duplicate" not in fired and "return_ratio" not in fired


def test_unknown_rule_type_is_an_error(sample_ledgers, cfg):
    cfg["rules"] = [{"type": "nonsense"}]
    with pytest.raises(ValueError, match="unknown type"):
        analyze(sample_ledgers, cfg)


def test_clean_books_raise_no_flags(cfg):
    from tally_ledger_analytics.contract import finish

    entries = [{"date": f"2025-{m:02d}-10", "side": "Cr", "party": "Steady Supplier", "vtype": "Journal",
                "vch": f"J-{m}", "debit": 10000.0 + m, "credit": 0.0} for m in range(4, 13)]
    led = finish([{"name": "Rent", "opening": 0.0, "closing": None, "closing_side": None, "entries": entries}])
    cfg["rules"] = []
    assert analyze(led, cfg)["flags"] == []


def test_flag_text_comes_from_the_data(sample_ledgers, cfg):
    # rename every party: no old name may survive in any flag text
    old = {e["party"] for x in sample_ledgers for e in x["entries"]} - set(cfg["placeholder_parties"])
    mapping = {p: f"Party {i:02d}" for i, p in enumerate(sorted(old))}
    for x in sample_ledgers:
        for e in x["entries"]:
            e["party"] = mapping.get(e["party"], e["party"])
    data = analyze(copy.deepcopy(sample_ledgers), cfg)
    text = " ".join(f["title"] + f["what"] + f["why"] + f["ask"] for f in data["flags"])
    assert not [p for p in old if p in text]
    assert len(data["flags"]) == 13


def test_financial_months():
    assert financial_months(["2025-04-01", "2026-03-31"], 4) == [f"2025-{m:02d}" for m in range(4, 13)] + \
        [f"2026-{m:02d}" for m in range(1, 4)]
    assert financial_months(["2024-02-01"], 1) == [f"2024-{m:02d}" for m in range(1, 13)]
    assert len(financial_months(["2024-05-01", "2025-06-01"], 4)) == 24


def test_party_ledgers_turn_a_creditor_account_into_expense(cfg):
    from tally_ledger_analytics.analyze import build_records
    from tally_ledger_analytics.contract import finish

    creditor = finish([{"name": "Lumen Power Distribution", "opening": 0.0, "closing": None, "closing_side": None,
                        "entries": [
                            {"date": "2025-04-30", "side": "Dr", "party": "Electricity Charges", "vtype": "Journal",
                             "vch": "J-1", "debit": 0.0, "credit": 52000.0},
                            {"date": "2025-05-10", "side": "Cr", "party": "Bank", "vtype": "Payment", "vch": "PY-1",
                             "debit": 52000.0, "credit": 0.0}]}])
    cfg["party_ledgers"] = {"Lumen Power Distribution": "Electricity (supplier account)"}
    (r,) = build_records(creditor, cfg)  # the payment is not an expense
    assert (r["led"], r["party"], r["amt"]) == ("Electricity (supplier account)", "Lumen Power Distribution", 52000.0)
