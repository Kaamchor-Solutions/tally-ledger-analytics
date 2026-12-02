"""Rules that need no configuration beyond thresholds."""
from __future__ import annotations

import collections
import statistics

from ..fmt import dlong, month_name, plural


def exact_duplicate(ctx) -> None:
    """Same ledger, party, date, amount and voucher number, more than once."""
    g = collections.defaultdict(list)
    for r in ctx.recs:
        if r["amt"] > 0:
            g[(r["led"], r["party"], r["date"], r["amt"], r["vch"])].append(r)
    dup = [v for v in g.values() if len(v) > 1]
    if not dup:
        return
    rs = [r for v in dup for r in v]
    extra = sum(v[0]["amt"] * (len(v) - 1) for v in dup)
    leds = sorted({v[0]["led"] for v in dup})
    ctx.flag("exact_duplicate", "high", "Duplicate entry",
             f"The same bill is entered more than once ({plural(len(dup), 'case')})", extra,
             f"{plural(len(dup), 'bill')} appear more than once with the same party, date, amount and voucher "
             f"number, in {', '.join(leds)}. The extra entries add {ctx.money.full(extra)}.",
             "If the party was also paid more than once, this is a direct loss. If not, the expense is overstated.",
             "For each case: show the one invoice. Was it paid once or more? Reverse the extra entry.",
             leds[0] if len(leds) == 1 else None, rs)


def same_party_day_amount(ctx) -> None:
    """Same party, same day, same amount on a different voucher number."""
    th = ctx.th
    g = collections.defaultdict(list)
    for r in ctx.recs:
        if (r["amt"] >= th["same_day_min_amount"] and not ctx.placeholder(r["party"])
                and not any(r["led"] == x for x in th.get("same_day_exclude_ledgers") or ())):
            g[(r["led"], r["party"], r["date"], r["amt"])].append(r)
    same = [v for v in g.values() if len({r["vch"] for r in v}) > 1]
    if not same:
        return
    rs = [r for v in same for r in v]
    v0 = max(same, key=lambda v: v[0]["amt"])
    ctx.flag("same_party_day_amount", "medium", "Duplicate entry",
             f"Same party, same day, same amount, different voucher ({plural(len(same), 'case')})",
             sum(v[0]["amt"] * (len(v) - 1) for v in same),
             f"{plural(len(same), 'group')} of entries share party, date and amount but carry different voucher "
             f"numbers. The largest: {len(v0)} entries of {ctx.money.full(v0[0]['amt'])} to {v0[0]['party']} on "
             f"{dlong(v0[0]['date'])}.",
             "They can be separate real bills, or one bill entered again under a new number.",
             "Show the invoices with their own invoice numbers for each entry.", None, rs)


def unnamed_party(ctx) -> None:
    """Entries with no named party or a placeholder party (one flag per placeholder)."""
    by = collections.defaultdict(list)
    for r in ctx.recs:
        if ctx.placeholder(r["party"]) and r["amt"] > 0:
            by[r["party"]].append(r)
    for party, rs in sorted(by.items()):
        a = sum(r["amt"] for r in rs)
        leds = collections.Counter()
        for r in rs:
            leds[r["led"]] += r["amt"]
        top = "; ".join(f"{k} ({ctx.money.short(v)})" for k, v in leds.most_common(4))
        ctx.flag("unnamed_party", "high" if a >= ctx.th["placeholder_high_amount"] else "medium",
                 "Party not visible", f"{ctx.money.short(a)} booked to \"{party}\" with no named party "
                 f"({plural(len(rs), 'entry', 'entries')})", a,
                 f"{plural(len(rs), 'entry', 'entries')} show \"{party}\" where a supplier name should be. "
                 f"The largest ledgers: {top}.",
                 "The books do not show who received this money, so rates and repeat payments cannot be checked.",
                 "Who approved these entries? Is there a named bill for each? Set an amount above which a named "
                 "party is required.", None, sorted(rs, key=lambda r: -r["amt"]))


def _spike_flagged(ctx, led, month) -> bool:
    return any(f["rule"] == "monthly_spike" and f["led"] == led and f.get("month") == month for f in ctx.flags)


def monthly_spike(ctx) -> None:
    """A month far above the ledger's median month (ledgers with regular activity only)."""
    th = ctx.th
    for led, v in ctx.monthly.items():
        if led in ctx.capital or sum(1 for x in v if x > 0) < th["spike_min_active_months"]:
            continue
        medn = statistics.median(v)
        for m, x in zip(ctx.months, v, strict=True):
            if medn > 0 and x > th["spike_ratio"] * medn and x - medn > th["spike_min_excess"]:
                rs = sorted((r for r in ctx.by_led[led] if r["date"][:7] == m), key=lambda r: -r["amt"])
                big, mn = rs[0], month_name(m)
                ratio = f"{x / medn:.1f} times" if x / medn < 10 else "far above"
                ctx.flag("monthly_spike", "high" if x - medn > th["spike_high_excess"] else "medium", "Monthly spike",
                         f"{led}: {mn} is {ratio} the usual month", x - medn,
                         f"{ctx.money.full(x)} was booked in {mn}. The usual (median) month is {ctx.money.full(medn)}. "
                         f"The largest entry is {ctx.money.full(big['amt'])} to {big['party']} on {dlong(big['date'])}.",
                         "A month far above the usual level needs a reason: a real one-time need, a late bill, "
                         "or a wrong entry.",
                         f"What was bought in {mn} and who approved it? Show the bill for the largest entry.",
                         led, rs[:15])
                ctx.flags[-1]["month"] = m


def year_end_spike(ctx) -> None:
    """Large entries in the last month of the financial year against the average of the others."""
    th = ctx.th
    last = ctx.months[-1]
    n = len(ctx.months) - 1
    for led, v in ctx.monthly.items():
        if led in ctx.capital or n < 1:
            continue
        avg = sum(v[:-1]) / n
        if v[-1] > th["year_end_min_amount"] and v[-1] > th["year_end_ratio"] * (avg or 1) \
                and not _spike_flagged(ctx, led, last):
            rs = sorted((r for r in ctx.by_led[led] if r["date"][:7] == last), key=lambda r: -r["amt"])
            mn = month_name(last)
            ctx.flag("year_end_spike", "medium", "Year-end entry",
                     f"{led}: large entries in {mn}, the last month of the year", v[-1],
                     f"{ctx.money.full(v[-1])} in {mn}. The average of the other months is {ctx.money.full(avg)}. "
                     f"Largest entry: {ctx.money.full(rs[0]['amt'])} to {rs[0]['party']} on {dlong(rs[0]['date'])}.",
                     "Large entries at year end can be bills of the whole year booked late, or expenses added to "
                     "reduce profit. Either way, month-by-month control was not possible.",
                     "Why was this not booked in the month of the bill? Show the bills.", led, rs[:10])


def reused_voucher(ctx) -> None:
    """One voucher number used for different bills (different party, date or amount) within a ledger."""
    vtypes = set(ctx.th["reused_voucher_vtypes"])
    for led, rs_all in sorted(ctx.by_led.items()):
        vg = collections.defaultdict(list)
        for r in rs_all:
            if r["vtype"] in vtypes and r["vch"]:
                vg[r["vch"]].append(r)
        rep = [v for v in vg.values() if len(v) > 1 and len({(r["party"], r["date"], r["amt"]) for r in v}) > 1]
        if not rep:
            continue
        ex = rep[0]
        ctx.flag("reused_voucher", "low", "Data quality",
                 f"{led}: {plural(len(rep), 'voucher number')} used for different bills", 0,
                 f"Voucher {ex[0]['vch']} appears on {len(ex)} bills: "
                 + "; ".join(f"{r['party']} {ctx.money.full(r['amt'])} on {dlong(r['date'])}" for r in ex[:3]) + ".",
                 "Voucher numbers should be unique. Repeats suggest numbers are typed by hand, so a bill can be "
                 "entered twice without a warning.",
                 "Turn on automatic voucher numbering and the duplicate-invoice warning in Tally.", led,
                 [r for v in rep for r in v])


def copied_narration(ctx) -> None:
    """The same narration text on entries of different parties."""
    n = collections.defaultdict(list)
    for r in ctx.recs:
        if r["narr"].strip():
            n[r["narr"].strip()].append(r)
    for text, rs in sorted(n.items()):
        parties = sorted({r["party"] for r in rs})
        if len(parties) > 1:
            shown = text if len(text) <= 120 else text[:117] + "..."
            ctx.flag("copied_narration", "low", "Data quality",
                     f"The same narration is on entries of {plural(len(parties), 'different party', 'different parties')}",
                     0, f"The text \"{shown}\" is on {plural(len(rs), 'entry', 'entries')} for "
                        f"{', '.join(parties[:5])}{' and others' if len(parties) > 5 else ''}.",
                     "A copied narration suggests entries are made from an old entry, not from the bill.",
                     "Check each entry against its own bill.", rs[-1]["led"], rs)
