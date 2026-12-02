"""Rule types switched on and parameterised from config.yaml ``rules:``."""
from __future__ import annotations

import collections
import datetime as dt

from ..fmt import dlong, plural


def _ledgers(ctx, spec, key="ledger") -> list[str]:
    pat = spec.get(key)
    if not pat:
        raise ValueError(f"rule {spec.get('type')}: '{key}' is required")
    return ctx.ledgers_matching(pat)


def vendor_concentration(ctx, spec) -> None:
    """One party takes at least ``min_share`` of a ledger's total.

    spec: ledger (name or glob), min_share (default 0.6), min_total (default 0), severity (default medium)
    """
    share = float(spec.get("min_share", 0.6))
    for led in _ledgers(ctx, spec):
        rs = ctx.by_led[led]
        total = ctx.total[led]
        if total <= float(spec.get("min_total", 0)) or total <= 0:
            continue
        by = collections.Counter()
        for r in rs:
            if not ctx.placeholder(r["party"]):
                by[r["party"]] += r["amt"]
        if not by:
            continue
        party, v = by.most_common(1)[0]
        if v / total < share:
            continue
        mine = [r for r in rs if r["party"] == party]
        amounts = collections.Counter(r["amt"] for r in mine)
        (amt, k), = amounts.most_common(1)
        round_n = sum(1 for r in mine if r["amt"] % 1000 == 0)
        extra = []
        if k > 1:
            extra.append(f"{ctx.money.full(amt)} appears {k} times")
        if round_n:
            extra.append(f"{round_n} of {len(mine)} entries are round thousands")
        ctx.flag("vendor_concentration", spec.get("severity", "medium"), "Concentration",
                 f"{led}: {round(v / total * 100)}% goes to one party", v,
                 f"{party} received {ctx.money.short(v)} of {ctx.money.short(total)} in {led} "
                 f"({plural(len(mine), 'entry', 'entries')}; {len(by)} named "
                 f"{'party' if len(by) == 1 else 'parties'} in all)." + (" " + "; ".join(extra) + "." if extra else ""),
                 "One supplier with most of a ledger is not wrong by itself, but rates are then set without "
                 "competition, and round sums can be payments on account rather than bills for a measured quantity.",
                 "When were quotations last taken? Give the rate contract and the quantity behind each bill.",
                 led, sorted(mine, key=lambda r: -r["amt"]))


def contract_repair_overlap(ctx, spec) -> None:
    """A maintenance contract (AMC) and a repair ledger for the same asset both carry cost.

    spec: contract (ledger name or glob), repair (ledger name or glob), label (asset name for the text),
    severity (default high)
    """
    contracts, repairs = _ledgers(ctx, spec, "contract"), _ledgers(ctx, spec, "repair")
    ct = sum(ctx.total[k] for k in contracts)
    rp = sum(ctx.total[k] for k in repairs)
    if ct <= 0 or rp <= 0:
        return
    label = spec.get("label") or (repairs[0] if len(repairs) == 1 else "This asset")
    rrs = [r for k in repairs for r in ctx.by_led[k] if r["amt"] > 0]
    crs = [r for k in contracts for r in ctx.by_led[k] if r["amt"] > 0]
    same = collections.Counter(r["amt"] for r in rrs).most_common(1)
    same_txt = ""
    if same and same[0][1] > 1:
        amt, k = same[0]
        who = {r["party"] for r in rrs if r["amt"] == amt}
        same_txt = (f" {k} repair bills have exactly the same value, {ctx.money.full(amt)}"
                    f"{' from ' + next(iter(who)) if len(who) == 1 else ''}.")
    ctx.flag("contract_repair_overlap", spec.get("severity", "high"), "Pattern",
             f"{label}: contract and repair bills are both paid ({ctx.money.short(ct + rp)} in total)", rp,
             f"Contract: {ctx.money.short(ct)} in {plural(len(crs), 'entry', 'entries')}. "
             f"Repair: {ctx.money.short(rp)} in {plural(len(rrs), 'bill')}." + same_txt,
             "A maintenance contract usually covers repair. Repair bills beside it, especially of equal value, "
             "can be a second contract rather than breakdowns.",
             "Give the contract. What does it include? What is each repair bill for?",
             repairs[0] if len(repairs) == 1 else None, rrs + crs)


def return_ratio(ctx, spec) -> None:
    """Returns (e.g. Debit Notes) are a very small share of purchases in a ledger.

    spec: ledger, return_vtypes (default [Debit Note]), max_ratio (default 0.01), severity (default medium)
    """
    rvt = set(spec.get("return_vtypes") or ["Debit Note"])
    max_ratio = float(spec.get("max_ratio", 0.01))
    for led in _ledgers(ctx, spec):
        rs = ctx.by_led[led]
        ret = [r for r in rs if r["vtype"] in rvt]
        reta = -sum(r["amt"] for r in ret)
        bills = [r for r in rs if r["amt"] > 0 and r["vtype"] not in rvt]
        pur = sum(r["amt"] for r in bills)
        if pur <= 0 or reta / pur >= max_ratio:
            continue
        sup = {r["party"] for r in bills}
        ctx.flag("return_ratio", spec.get("severity", "medium"), "Pattern",
                 f"{led}: returns are only {reta / pur * 100:.2f}% of purchases", reta,
                 f"Purchases are {ctx.money.short(pur)} from {plural(len(sup), 'supplier')} "
                 f"({plural(len(bills), 'bill')}). Returns are {ctx.money.full(reta)} in "
                 f"{plural(len(ret), 'entry', 'entries')}.",
                 "A business of this size usually has damaged, expired or slow stock. Very low returns can mean "
                 "such stock is not returned for credit, or that it leaves in another way.",
                 "Give the damage or expiry register and the stock count. What happens to stock that cannot be sold?",
                 led, ret or sorted(bills, key=lambda r: -r["amt"])[:20])


def near_identical_bills(ctx, spec) -> None:
    """Two bills from one party within ``within_days`` whose amounts differ by less than ``tolerance``.

    spec: ledger (optional; all ledgers when absent), within_days (default 10), tolerance (default 0.02),
    min_amount (default 10000), severity (default high)
    """
    days, tol = int(spec.get("within_days", 10)), float(spec.get("tolerance", 0.02))
    min_amt = float(spec.get("min_amount", 10000))
    leds = _ledgers(ctx, spec) if spec.get("ledger") else sorted(ctx.by_led)
    for led in leds:
        by = collections.defaultdict(list)
        for r in ctx.by_led[led]:
            if r["amt"] >= min_amt and not ctx.placeholder(r["party"]):
                by[r["party"]].append(r)
        for party, rs in sorted(by.items()):
            rs = sorted(rs, key=lambda r: r["date"])
            pairs = []
            for a, b in zip(rs, rs[1:], strict=False):
                gap = (dt.date.fromisoformat(b["date"]) - dt.date.fromisoformat(a["date"])).days
                if gap <= days and abs(a["amt"] - b["amt"]) / max(a["amt"], b["amt"]) < tol \
                        and (a["vch"], a["amt"]) != (b["vch"], b["amt"]):
                    pairs.append((a, b, gap))
            if not pairs:
                continue
            a, b, gap = pairs[0]
            ctx.flag("near_identical_bills", spec.get("severity", "high"), "Duplicate entry",
                     f"{party}: two almost equal bills {gap} days apart ({ctx.money.full(a['amt'])} and "
                     f"{ctx.money.full(b['amt'])})", min(a["amt"], b["amt"]),
                     f"{party} has bills of {ctx.money.full(a['amt'])} ({dlong(a['date'])}) and "
                     f"{ctx.money.full(b['amt'])} ({dlong(b['date'])}) in {led}"
                     + (f", and {plural(len(pairs) - 1, 'more such pair')}" if len(pairs) > 1 else "")
                     + f". Total from this party in the ledger: {ctx.money.short(sum(r['amt'] for r in rs))}.",
                     "Two bills of almost the same value a few days apart can be the same work billed twice.",
                     "Give both invoices and the work each covers. What is the agreed fee?", led,
                     [r for p in pairs for r in p[:2]])
