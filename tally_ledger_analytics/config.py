"""config.yaml: groups, thresholds, configurable rules, meta, reader settings.

Every key is optional. ``load_config`` merges the file over ``DEFAULTS`` (dicts are
merged one level deep; lists and scalars are replaced).
"""
from __future__ import annotations

import copy
import fnmatch
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "meta": {
        "organisation": "Organisation",
        "books": None,             # legal name of the books, if different
        "period": None,            # derived from the data when not set
        "source": None,            # derived from the input file when not set
        "currency": "Rs",
        "number_format": "en-IN",  # en-IN: lakh/crore grouping; anything else: thousands/millions
        "scope_note": (
            "This report reads expense ledgers only. Salaries, revenue, stock and balances owed "
            "are not in it unless their ledgers were exported, so it cannot show profit."
        ),
    },
    "financial_year": {"start_month": 4},
    "groups": [],
    "default_group": "Other expenses",
    "capital_groups": [],
    "highlight_group": None,        # the group shown as its own series in the month chart
    "party_ledgers": {},            # creditor ledger name -> expense label; bills (credits) become expense
    "party_ledger_bill_vtypes": ["Journal", "Purchase"],
    "placeholder_parties": ["(no name)", "Cash"],
    "disabled_rules": [],
    "thresholds": {
        "same_day_min_amount": 5000,
        "same_day_exclude_ledgers": [],
        "spike_ratio": 2.0,
        "spike_min_excess": 50000,
        "spike_high_excess": 500000,
        "spike_min_active_months": 6,
        "year_end_ratio": 4.0,
        "year_end_min_amount": 50000,
        "placeholder_high_amount": 500000,
        "reused_voucher_vtypes": ["Purchase"],
        "max_flag_entries": 200,
    },
    "rules": [],
    "activity": {
        "inputs": [
            {"key": "revenue", "label": "Revenue", "kind": "money"},
            {"key": "orders", "label": "Orders or units sold", "kind": "count"},
        ],
    },
    "ingest": {
        "include_parents": ["Direct Expenses", "Indirect Expenses", "Purchase Accounts", "Fixed Assets"],
        "include_ledgers": [],
        "exclude_ledgers": [],
        "csv": {},
        "pdf": {},
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def load_config(path: str | Path | None = None) -> dict:
    if path is None:
        return copy.deepcopy(DEFAULTS)
    import yaml

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: config must be a mapping")
    return _merge(DEFAULTS, raw)


def matches(name: str, pattern: str) -> bool:
    """Case-insensitive match of a ledger name against an exact name or a glob (``Purchases*``)."""
    n, p = name.casefold(), pattern.casefold()
    return n == p or fnmatch.fnmatchcase(n, p)


def match_any(name: str, patterns) -> bool:
    return any(matches(name, p) for p in patterns or ())


def group_of(name: str, cfg: dict) -> str:
    """First group whose keyword starts or occurs in the ledger name (case-insensitive)."""
    n = name.casefold()
    for g in cfg["groups"]:
        for k in g.get("ledgers", []):
            if matches(name, k):
                return g["name"]
    for g in cfg["groups"]:
        for k in g.get("keywords", []):
            if k.casefold() in n:
                return g["name"]
    return cfg["default_group"]
