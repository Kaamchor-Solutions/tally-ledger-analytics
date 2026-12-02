"""Flag rules. Each rule reads the analysis context and adds flags to it.

A flag is a prompt for a person to check the bill, contract or register. It is not
a finding of error or fraud.
"""
from __future__ import annotations

from . import configurable, generic

GENERIC = {
    "exact_duplicate": generic.exact_duplicate,
    "same_party_day_amount": generic.same_party_day_amount,
    "unnamed_party": generic.unnamed_party,
    "monthly_spike": generic.monthly_spike,
    "year_end_spike": generic.year_end_spike,
    "reused_voucher": generic.reused_voucher,
    "copied_narration": generic.copied_narration,
}

CONFIGURABLE = {
    "vendor_concentration": configurable.vendor_concentration,
    "contract_repair_overlap": configurable.contract_repair_overlap,
    "return_ratio": configurable.return_ratio,
    "near_identical_bills": configurable.near_identical_bills,
}


def run_rules(ctx) -> None:
    off = set(ctx.cfg.get("disabled_rules") or ())
    for name, fn in GENERIC.items():
        if name not in off:
            fn(ctx)
    for i, spec in enumerate(ctx.cfg.get("rules") or ()):
        kind = spec.get("type")
        if kind not in CONFIGURABLE:
            raise ValueError(f"config rules[{i}]: unknown type {kind!r}; expected one of {sorted(CONFIGURABLE)}")
        if kind not in off:
            CONFIGURABLE[kind](ctx, spec)
